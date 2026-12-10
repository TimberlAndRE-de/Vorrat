import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:provider/provider.dart';
import 'package:vorrat/api/client.dart';
import 'package:vorrat/models/models.dart';
import 'package:vorrat/state/settings_provider.dart';
import 'package:vorrat/state/stock_provider.dart';
import 'package:vorrat/l10n/app_localizations.dart';
import 'package:vorrat/screens/product_edit_screen.dart';
import 'package:vorrat/screens/product_detail_screen.dart';
import 'package:vorrat/widgets/edit_shopping_list_item_sheet.dart';

final p=Product(id:3,productUuid:'synthetic',name:'Synthetic',quantityUnit:'kg',lowStockThreshold:1.234,targetStockLevel:2.345,defaultConsumeAmount:0.125);
final item=ShoppingListItem(id:1,itemUuid:'synthetic-shopping',name:'Synthetic',amount:2,done:false,createdAt:DateTime(2026));
class NumericApi extends ApiClient {
 NumericApi():super(SettingsProvider());
 final products=<Map<String,dynamic>>[],stock=<Map<String,dynamic>>[],shopping=<Map<String,dynamic>>[];
 @override Future<List<Category>> listCategories({int? limit,int? offset}) async=>[];
 @override Future<List<Location>> listLocations() async=>[];
 @override Future<List<Product>> listProducts({String? barcode,String? search,int? limit,int? offset}) async=>[];
 @override Future<Product> createProduct(Map<String,dynamic> payload) async {products.add(payload);return p;}
 @override Future<Product> updateProduct(int id,Map<String,dynamic> payload,{Product? expected}) async {products.add(payload);return p;}
 @override Future<void> addStock(Map<String,dynamic> payload) async {stock.add(payload);}
 @override Future<ShoppingListItem> updateShoppingListItem(int id,Map<String,dynamic> payload,{ShoppingListItem? expected}) async {shopping.add(payload);return item;}
}
void main(){
 for(final lang in ['de','en']){
  for(final form in ['product','manual','shopping']){
   testWidgets('numeric form rejects invalid text and accepts decimal comma $lang $form',(tester) async {
    tester.view.physicalSize=const Size(1000,1200);tester.view.devicePixelRatio=1;addTearDown(tester.view.resetPhysicalSize);addTearDown(tester.view.resetDevicePixelRatio);
    final api=NumericApi();
    final page=form=='product'?ProductEditScreen(product:p):form=='manual'?const ProductDetailScreen():Scaffold(body:EditShoppingListItemSheet(item:item));
    await tester.pumpWidget(MultiProvider(providers:[ChangeNotifierProvider<ApiClient>.value(value:api),ChangeNotifierProvider<SettingsProvider>.value(value:api.settings),ChangeNotifierProvider<StockProvider>.value(value:StockProvider(api))],child:MaterialApp(locale:Locale(lang),localizationsDelegates:AppLocalizations.localizationsDelegates,supportedLocales:AppLocalizations.supportedLocales,home:page)));
    await tester.pumpAndSettle();
    final l10n=AppLocalizations.of(tester.element(find.byType(Scaffold).first))!;
    final label=form=='product'?l10n.lowStockThresholdLabel:l10n.amountFieldLabel;
    final field=find.byWidgetPredicate((w)=>w is TextField && w.decoration?.labelText==label);
    if(form=='product')await tester.scrollUntilVisible(field,200,scrollable:find.byType(Scrollable).first);
    await tester.pumpAndSettle();
    if(form=='product')expect(tester.widget<TextField>(field).controller!.text,'1.2340');
    if(form=='manual')await tester.enterText(find.byType(TextField).first,'Synthetic manual');
    await tester.enterText(field,'invalid');
    final save=find.widgetWithText(FilledButton,l10n.saveButton);
    if(form!='shopping')await tester.scrollUntilVisible(save,200,scrollable:find.byType(Scrollable).first);
    await tester.pumpAndSettle();await tester.tap(save);await tester.pumpAndSettle();
    expect(api.products,isEmpty);expect(api.stock,isEmpty);expect(api.shopping,isEmpty);
    expect(tester.widget<TextField>(field).controller!.text,'invalid');
    await tester.enterText(field,'1,5');await tester.ensureVisible(save);await tester.pumpAndSettle();await tester.tap(save);await tester.pumpAndSettle();
    if(form=='product')expect(api.products.single['low_stock_threshold'],1.5);
    if(form=='manual')expect(api.stock.single['amount'],1.5);
    if(form=='shopping')expect(api.shopping.single['amount'],1.5);
    expect(tester.takeException(),isNull);
   });
  }
 }
}
