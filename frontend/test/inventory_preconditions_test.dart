import 'dart:convert';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:vorrat/api/client.dart';
import 'package:vorrat/models/models.dart';
import 'package:vorrat/state/settings_provider.dart';

void main(){
  setUp(()=>SharedPreferences.setMockInitialValues({}));
  test('captured batch revision is transmitted without re-reading live identity',() async {
    final settings=SettingsProvider();await settings.setServerUrl('https://inventory.example');
    final requests=<http.Request>[];
    final api=ApiClient(settings,client:MockClient((request) async {
      requests.add(request);
      if(request.url.path=='/api/auth/login')return http.Response('{"user":{"id":1,"is_admin":true},"csrf_token":"csrf"}',200);
      return http.Response('{}',200);
    }));
    await api.login('admin','synthetic-password');requests.clear();
    final old=StockItem(id:7,batchUuid:'captured-batch',revision:4,productId:3,amount:2,productName:'Synthetic',status:'ok');
    await api.updateStock(7,{'amount':5},expected:old);
    expect(requests.length,1);expect(requests.single.method,'PATCH');
    expect(jsonDecode(requests.single.headers['X-Vorrat-Objects']!),{'stock:7':['captured-batch',4]});
    await expectLater(api.updateStock(7,{'amount':8}),throwsStateError);
    expect(requests.length,1);
    api.dispose();
  });
  test('Undo operation identity survives retries and is cleared across accounts',() async {
    final settings=SettingsProvider();await settings.setServerUrl('https://inventory.example');
    final requests=<http.Request>[];
    final api=ApiClient(settings,client:MockClient((request) async {
      requests.add(request);
      if(request.url.path=='/api/auth/login')return http.Response('{"user":{"id":1,"is_admin":true},"csrf_token":"csrf"}',200);
      if(request.url.path.endsWith('/consume'))return http.Response('{"consumption_log_id":9,"operation_uuid":"operation-original"}',200);
      return http.Response('{}',200);
    }));
    await api.login('admin','synthetic-password');
    final old=StockItem(id:7,batchUuid:'captured-batch',revision:4,productId:3,amount:2,productName:'Synthetic',status:'ok');
    expect(await api.consumeStock(7,1,expected:old),9);
    await api.undoConsumeStock(9);await api.undoConsumeStock(9);
    expect(requests.where((r)=>r.url.path.contains('/undo/')).map((r)=>r.headers['X-Vorrat-Operation']),['operation-original','operation-original']);
    await api.logout();await api.login('other','synthetic-password');
    final count=requests.length;
    await expectLater(api.undoConsumeStock(9),throwsStateError);expect(requests.length,count);
    api.dispose();
  });
}
