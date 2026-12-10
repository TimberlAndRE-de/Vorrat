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
  test('destination snapshots accompany stock create, patch, bulk and OCR without a lookup',() async {
    final settings=SettingsProvider();await settings.setServerUrl('https://inventory.example');
    final requests=<http.Request>[];
    final api=ApiClient(settings,client:MockClient((request) async {
      requests.add(request);
      if(request.url.path=='/api/auth/login')return http.Response('{"user":{"id":1,"is_admin":true},"csrf_token":"csrf"}',200);
      return http.Response('{"moved":1}',200);
    }));
    await api.login('admin','synthetic-password');requests.clear();
    final row=StockItem(id:7,batchUuid:'batch',revision:4,productId:3,amount:2,productName:'Synthetic',status:'ok');
    final destination={'location_id':9,'location_uuid':'captured-destination'};
    await api.addStock({'product_id':3,...destination,'amount':1});
    await api.updateStock(7,destination,expected:row);
    await api.bulkMoveStock([7],9,expected:[row],locationUuid:'captured-destination');
    await api.confirmExpiry(7,'batch',previousDate:null,previousKind:'best_before',date:'2032-02-20',kind:'use_by',source:'ocr',revision:4,updates:destination);
    expect(requests.length,4);
    for(final request in requests){
      expect(request.method,isNot('GET'));
      expect(jsonDecode(request.headers['X-Vorrat-Objects']!)['location:9'],'captured-destination');
    }
    expect(jsonDecode(requests[1].headers['X-Vorrat-Objects']!)['stock:7'],['batch',4]);
    await expectLater(api.addStock({'location_id':9,'amount':1}),throwsStateError);
    await expectLater(api.updateStock(7,{'location_id':9},expected:row),throwsStateError);
    await expectLater(api.bulkMoveStock([7],9,expected:[row]),throwsStateError);
    expect(requests.length,4);
    await api.updateStock(7,{'location_id':null},expected:row);
    expect(jsonDecode(requests.last.headers['X-Vorrat-Objects']!),{'stock:7':['batch',4]});
    api.dispose();
  });
  test('named edits use captured lifetimes and related product references preserve them',() async {
    final settings=SettingsProvider();await settings.setServerUrl('https://inventory.example');
    final requests=<http.Request>[];
    final api=ApiClient(settings,client:MockClient((request) async {
      requests.add(request);
      if(request.url.path=='/api/auth/login')return http.Response('{"user":{"id":1,"is_admin":true},"csrf_token":"csrf"}',200);
      return http.Response('{"id":9,"name":"Renamed","location_uuid":"old-location","category_uuid":"old-category"}',200);
    }));
    await api.login('admin','synthetic-password');requests.clear();
    await api.renameLocation(9,'Renamed',locationUuid:'old-location');
    await api.deleteLocation(9,locationUuid:'old-location');
    await api.renameCategory(9,'Renamed',categoryUuid:'old-category');
    await api.deleteCategory(9,categoryUuid:'old-category');
    for(final request in requests.take(2)){expect(jsonDecode(request.headers['X-Vorrat-Objects']!),{'location:9':'old-location'});}
    for(final request in requests.skip(2)){expect(jsonDecode(request.headers['X-Vorrat-Objects']!),{'category:9':'old-category'});}
    await api.createProduct({'name':'Synthetic','default_location_id':9,'default_location_uuid':'old-location','category_id':9,'category_uuid':'old-category'});
    expect(jsonDecode(requests.last.headers['X-Vorrat-Objects']!),{'location:9':'old-location','category:9':'old-category'});
    await expectLater(api.deleteLocation(9),throwsStateError);
    await expectLater(api.renameCategory(9,'Unsafe'),throwsStateError);
    expect(requests.length,5);
    api.dispose();
  });

}
