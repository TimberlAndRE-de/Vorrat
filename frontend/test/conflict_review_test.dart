import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:provider/provider.dart';
import 'package:vorrat/api/client.dart';
import 'package:vorrat/models/models.dart';
import 'package:vorrat/state/settings_provider.dart';
import 'package:vorrat/state/stock_provider.dart';
import 'package:vorrat/l10n/app_localizations.dart';
import 'package:vorrat/widgets/add_batch_sheet.dart';

final product=Product(id:3,productUuid:'product',name:'Synthetic',quantityUnit:'kg');
StockItem batch(int revision,double amount)=>StockItem(id:7,batchUuid:'batch',productUuid:'product',revision:revision,quantityUnit:'kg',productId:3,amount:amount,productName:'Synthetic',status:'ok');
class ConflictApi extends ApiClient {
  ConflictApi():super(SettingsProvider());
  final writes=<StockItem>[];
  @override Future<List<Location>> listLocations() async=>[];
  @override Future<List<StockItem>> listStock({int? locationId,int? productId,String? search,int? expiringWithinDays,int? categoryId,int? limit,int? offset}) async=>[batch(2,3)];
  @override Future<void> updateStock(int id,Map<String,dynamic> payload,{StockItem? expected}) async {
    writes.add(expected!);
    throw ApiException(409,'{"detail":"object_revision_changed"}');
  }
}
void main(){
 for(final language in ['de','en']){
  testWidgets('conflict keeps input, reviews current values and never replays automatically ($language)',(tester) async {
    tester.view.physicalSize=const Size(1000,1200);tester.view.devicePixelRatio=1;
    addTearDown(tester.view.resetPhysicalSize);addTearDown(tester.view.resetDevicePixelRatio);
    final api=ConflictApi();final stock=StockProvider(api);
    await tester.pumpWidget(MultiProvider(providers:[ChangeNotifierProvider<ApiClient>.value(value:api),ChangeNotifierProvider<StockProvider>.value(value:stock)],child:MaterialApp(locale:Locale(language),localizationsDelegates:AppLocalizations.localizationsDelegates,supportedLocales:AppLocalizations.supportedLocales,home:Scaffold(body:AddBatchSheet(product:product,entry:batch(1,4))))));
    await tester.pumpAndSettle();
    final amount=find.byType(TextField).first;
    await tester.enterText(amount,'9');
    await tester.tap(find.widgetWithText(FilledButton,language=='de'?'Speichern':'Save'));await tester.pump();await tester.pump(const Duration(milliseconds:500));
    expect(api.writes.length,1);expect(api.writes.single.revision,1);
    expect(find.text(language=='de'?'Aktuelle Werte prüfen':'Review current values'),findsOneWidget);
    await tester.tap(find.text(language=='de'?'Meine Eingaben zum Prüfen behalten':'Keep my input for review'));await tester.pumpAndSettle();
    expect(tester.widget<TextField>(amount).controller!.text,'9');expect(api.writes.length,1);
    await tester.tap(find.widgetWithText(FilledButton,language=='de'?'Speichern':'Save'));await tester.pump();await tester.pump(const Duration(milliseconds:500));
    expect(api.writes.length,2);expect(api.writes.last.revision,2);
    await tester.tap(find.text(language=='de'?'Abbrechen':'Cancel').last);await tester.pumpAndSettle();
    expect(tester.takeException(),isNull);
  });
 }
}
