import 'dart:io';
import 'dart:ui' as ui;
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:provider/provider.dart';
import 'package:vorrat/api/client.dart';
import 'package:vorrat/models/models.dart';
import 'package:vorrat/state/settings_provider.dart';
import 'package:vorrat/state/stock_provider.dart';
import 'package:vorrat/l10n/app_localizations.dart';
import 'package:vorrat/widgets/add_batch_sheet.dart';

final product=Product(id:3,productUuid:'synthetic-product',name:'Synthetic household product with a deliberately long name',quantityUnit:'kg');
StockItem batch({String kind='use_by',DateTime? date})=>StockItem(id:7,batchUuid:'synthetic-batch',productUuid:'synthetic-product',quantityUnit:'kg',productId:3,amount:1.23456789012345,price:2.5,productName:product.name,status:'ok',expiryKind:kind,bestBeforeDate:date ?? DateTime(2020,2,29));
class FormApi extends ApiClient {
 FormApi():super(SettingsProvider());
 final writes=<Map<String,dynamic>>[];
 @override Future<List<Location>> listLocations() async=>[Location(id:1,name:'Synthetic long household storage location')];
 @override Future<List<StockItem>> listStock({int? locationId,int? productId,String? search,int? expiringWithinDays,int? categoryId,int? limit,int? offset}) async=>[];
 @override Future<void> updateStock(int id,Map<String,dynamic> payload,{StockItem? expected}) async {writes.add(payload);}
}
Future<void> capture(WidgetTester tester,GlobalKey boundary,String name) async {
 final directory=Platform.environment['SCREENSHOT_DIR'];if(directory==null)return;
 await tester.runAsync(() async {
  final image=await (boundary.currentContext!.findRenderObject() as RenderRepaintBoundary).toImage();
  final bytes=await image.toByteData(format:ui.ImageByteFormat.png);
  await File('$directory/$name.png').writeAsBytes(bytes!.buffer.asUint8List());image.dispose();
 });
}
Future<void> show(WidgetTester tester,FormApi api,GlobalKey boundary,String lang,StockItem entry,{Size size=const Size(360,800),double scale=1,double keyboard=0}) async {
 tester.view.physicalSize=size;tester.view.devicePixelRatio=1;
 addTearDown(tester.view.resetPhysicalSize);addTearDown(tester.view.resetDevicePixelRatio);addTearDown(tester.view.resetViewInsets);
 if(Platform.environment['SCREENSHOT_DIR']!=null){
  await tester.runAsync(() async {
   final root=Platform.environment['FLUTTER_ROOT'] ?? '/sdks/flutter';
   for(final font in {'Roboto':'$root/bin/cache/artifacts/material_fonts/Roboto-Regular.ttf','MaterialIcons':'$root/bin/cache/artifacts/material_fonts/MaterialIcons-Regular.otf'}.entries){
    final loader=FontLoader(font.key)..addFont(Future.value(ByteData.sublistView(await File(font.value).readAsBytes())));await loader.load();
   }
  });
 }
 await tester.pumpWidget(MultiProvider(providers:[ChangeNotifierProvider<ApiClient>.value(value:api),ChangeNotifierProvider<StockProvider>.value(value:StockProvider(api))],child:RepaintBoundary(key:boundary,child:MaterialApp(debugShowCheckedModeBanner:false,locale:Locale(lang),theme:ThemeData(fontFamily:'Roboto'),localizationsDelegates:AppLocalizations.localizationsDelegates,supportedLocales:AppLocalizations.supportedLocales,builder:(context,child)=>MediaQuery(data:MediaQuery.of(context).copyWith(textScaler:TextScaler.linear(scale)),child:child!),home:Scaffold(body:Builder(builder:(context)=>TextButton(onPressed:()=>AddBatchSheet.show(context,product,entry:entry),child:const Text('Open synthetic form'))))))));
 await tester.tap(find.text('Open synthetic form'));await tester.pumpAndSettle();
 tester.view.viewInsets=FakeViewPadding(bottom:keyboard);await tester.pumpAndSettle();
}
void main(){
 for(final lang in ['de','en']){
  for(final view in [(360.0,800.0,300.0,1.0),(800.0,360.0,0.0,1.0),(800.0,360.0,300.0,1.0),(360.0,800.0,380.0,2.0),(1200.0,900.0,0.0,2.0)]){
   testWidgets('scroll reaches actions without overflow $lang $view',(tester) async {
    final api=FormApi(),boundary=GlobalKey();
    await show(tester,api,boundary,lang,batch(),size:Size(view.$1,view.$2),keyboard:view.$3,scale:view.$4);
    expect(tester.takeException(),isNull);
    final save=find.widgetWithText(FilledButton,lang=='de'?'Speichern':'Save');
    await tester.ensureVisible(save);await tester.pumpAndSettle();
    expect(tester.getRect(save).overlaps(Rect.fromLTWH(0,0,view.$1,view.$2-view.$3)),isTrue);
    await capture(tester,boundary,'batch-$lang-${view.$1.toInt()}x${view.$2.toInt()}-keyboard${view.$3.toInt()}-scale${view.$4}');
    expect(tester.takeException(),isNull);
   });
  }
  testWidgets('decimal validation preserves price and full editable amount $lang',(tester) async {
   final api=FormApi(),boundary=GlobalKey();await show(tester,api,boundary,lang,batch());
   final fields=find.byType(TextField);expect(tester.widget<TextField>(fields.first).controller!.text,'1.23456789012345');
   await tester.enterText(fields.first,'1,5');await tester.enterText(fields.at(1),'invalid price');
   final save=find.widgetWithText(FilledButton,lang=='de'?'Speichern':'Save');await tester.ensureVisible(save);await tester.tap(save);await tester.pumpAndSettle();
   expect(api.writes,isEmpty);expect(tester.widget<TextField>(fields.at(1)).controller!.text,'invalid price');
   await tester.ensureVisible(fields.at(1));await tester.pumpAndSettle();await capture(tester,boundary,'decimal-validation-$lang');
   await tester.enterText(fields.at(1),'1,75');await tester.ensureVisible(save);await tester.tap(save);await tester.pumpAndSettle();
   expect(api.writes.single['amount'],1.5);expect(api.writes.single['price'],1.75);expect(api.writes.single['expiry_kind'],'use_by');
   expect(tester.takeException(),isNull);
  });
  for(final kind in ['best_before','use_by','expiration','unknown']){
   testWidgets('stored kind stays explicit $lang $kind',(tester) async {
    final api=FormApi(),boundary=GlobalKey();await show(tester,api,boundary,lang,batch(kind:kind));
    final selector=find.byType(DropdownButtonFormField<String>);await tester.ensureVisible(selector);await tester.pumpAndSettle();
    expect(tester.widget<DropdownButtonFormField<String>>(selector).initialValue,kind);
    if(kind=='use_by')await capture(tester,boundary,'use-by-$lang');
    expect(tester.takeException(),isNull);
   });
  }
  for(final year in [1900,2020,2100,9999]){
   testWidgets('stored year remains editable without clamping $lang $year',(tester) async {
    final api=FormApi(),boundary=GlobalKey();await show(tester,api,boundary,lang,batch(date:DateTime(year,2,28)));
    final chip=find.widgetWithText(ActionChip,'$year-02-28');await tester.ensureVisible(chip);await tester.tap(chip);await tester.pumpAndSettle();
    expect(tester.widget<DatePickerDialog>(find.byType(DatePickerDialog)).initialDate,DateTime(year,2,28));
    if(year==2020)await capture(tester,boundary,'old-date-$lang');expect(tester.takeException(),isNull);
   });
  }
 }
}
