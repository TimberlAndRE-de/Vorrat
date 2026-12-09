// Audit-only simulated UI probes. Assertions document baseline defects.
import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:provider/provider.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:vorrat/api/client.dart';
import 'package:vorrat/l10n/app_localizations.dart';
import 'package:vorrat/models/models.dart';
import 'package:vorrat/screens/product_batches_screen.dart';
import 'package:vorrat/screens/notifications_screen.dart';
import 'package:vorrat/state/settings_provider.dart';
import 'package:vorrat/state/stock_provider.dart';
import 'package:vorrat/widgets/add_batch_sheet.dart';
import '../../../frontend/test/smart_inventory_test.dart' as fixture;

class AuditApi extends fixture.SmartApi {
  Map<String,dynamic>? saved;
  final product=Product(id:1,name:'Synthetic family milk',quantityUnit:'l');
  final batch=StockItem(id:1,productId:1,amount:2,productName:'Synthetic family milk',status:'ok',
    bestBeforeDate:DateTime(2028,2,29),effectiveExpiryDate:DateTime(2028,2,29),expiryKind:'use_by');
  @override
  Future<Product> getProduct(int id) async=>product;
  @override
  Future<List<Location>> listLocations() async=>[Location(id:1,name:'Synthetic pantry'),Location(id:2,name:'Synthetic fridge'),Location(id:3,name:'Synthetic freezer')];
  @override
  Future<List<StockItem>> listStock({int? locationId,int? productId,String? search,int? expiringWithinDays,int? categoryId,int? limit,int? offset}) async=>[batch];
  @override
  Future<void> addStock(Map<String,dynamic> payload) async {saved=payload;}
}

void record(String name,Map<String,dynamic> values) {
  File('${Platform.environment['AUDIT_EVIDENCE']}/ui-results.jsonl').writeAsStringSync(
    '${jsonEncode({'case':name,...values})}\n',mode:FileMode.append);
}

Widget wrap(AuditApi api,Locale locale,Widget home,GlobalKey boundary,{double scale=1}) => MultiProvider(
  providers:[ChangeNotifierProvider<ApiClient>.value(value:api),ChangeNotifierProvider<SettingsProvider>.value(value:api.settings),
    ChangeNotifierProvider<StockProvider>(create:(_)=>StockProvider(api))],
  child:RepaintBoundary(key:boundary,child:MaterialApp(debugShowCheckedModeBanner:false,locale:locale,
    theme:ThemeData(useMaterial3:true,fontFamily:'Roboto',fontFamilyFallback:const ['ScreenshotFallback']),
    localizationsDelegates:AppLocalizations.localizationsDelegates,supportedLocales:AppLocalizations.supportedLocales,
    builder:(context,child)=>MediaQuery(data:MediaQuery.of(context).copyWith(textScaler:TextScaler.linear(scale)),child:child!),home:home)));

Future<void> prepare(WidgetTester tester,Size size) async {
  tester.view.physicalSize=size;tester.view.devicePixelRatio=1;
  addTearDown(tester.view.resetPhysicalSize);addTearDown(tester.view.resetDevicePixelRatio);
  await fixture.fonts(tester);
}

void main() {
  setUp(()=>SharedPreferences.setMockInitialValues({}));
  for(final locale in AppLocalizations.supportedLocales) {
    for(final size in [const Size(360,800),const Size(390,844),const Size(430,932),const Size(768,1024),const Size(1440,900),const Size(1920,1080),const Size(844,390)]) {
      for(final keyboard in [false,true]) {
        if(keyboard && size!=const Size(390,844) && size!=const Size(360,800))continue;
        testWidgets('batch layout ${locale.languageCode} $size keyboard=$keyboard',(tester)async{
          await prepare(tester,size);
          if(keyboard){tester.view.viewInsets=const FakeViewPadding(bottom:300);addTearDown(tester.view.resetViewInsets);}
          final api=AuditApi(),boundary=GlobalKey(),errors=<String>[];
          final original=FlutterError.onError;
          try {
            FlutterError.onError=(details)=>errors.add(details.exceptionAsString());
            await tester.pumpWidget(wrap(api,locale,Scaffold(body:Builder(builder:(context)=>TextButton(
              onPressed:()=>AddBatchSheet.show(context,api.product),child:const Text('Open batch form')))),boundary));
            await tester.tap(find.text('Open batch form'));await tester.pumpAndSettle();
          } finally {FlutterError.onError=original;}
          final name='batch-${locale.languageCode}-${size.width.toInt()}x${size.height.toInt()}${keyboard?'-keyboard300':''}';
          record(name,{'width':size.width,'height':size.height,'keyboard_inset':keyboard?300:0,'errors':errors});
          await fixture.screenshot(tester,boundary,name);
        });
      }
    }
    testWidgets('invalid or German decimal quantity is silently saved as one $locale',(tester)async{
      await prepare(tester,const Size(1440,900));final api=AuditApi(),boundary=GlobalKey();
      await tester.pumpWidget(wrap(api,locale,Scaffold(body:Builder(builder:(context)=>TextButton(
        onPressed:()=>AddBatchSheet.show(context,api.product),child:const Text('Open')))),boundary));
      await tester.tap(find.text('Open'));await tester.pumpAndSettle();
      await tester.enterText(find.byType(TextField).first,'1,5');await tester.pump();
      await fixture.screenshot(tester,boundary,'quantity-comma-${locale.languageCode}-1440x900');
      final l10n=AppLocalizations.of(tester.element(find.byType(AddBatchSheet)))!;
      await tester.tap(find.text(l10n.addButton));await tester.pumpAndSettle();
      expect(api.saved?['amount'],1);
      record('quantity-${locale.languageCode}',{'typed':'1,5','saved_amount':api.saved?['amount']});
    });
    testWidgets('use-by batch is labelled best-before in normal batch list $locale',(tester)async{
      await prepare(tester,const Size(390,844));final api=AuditApi(),boundary=GlobalKey();
      await tester.pumpWidget(wrap(api,locale,const ProductBatchesScreen(productId:1,productName:'Synthetic family milk'),boundary));
      await tester.pumpAndSettle();final l10n=AppLocalizations.of(tester.element(find.byType(ProductBatchesScreen)))!;
      final label=l10n.bbdLabel('2028-02-29');expect(find.textContaining(label),findsOneWidget);
      await tester.ensureVisible(find.textContaining(label));await tester.pumpAndSettle();
      await fixture.screenshot(tester,boundary,'use-by-${locale.languageCode}-390x844');
      record('use-by-${locale.languageCode}',{'stored_kind':'use_by','displayed_label':label});
    });
    testWidgets('old stored date cannot open its calendar $locale',(tester)async{
      await prepare(tester,const Size(1440,900));final api=AuditApi(),boundary=GlobalKey();
      final old=StockItem(id:1,productId:1,amount:2,productName:'Synthetic',status:'expired',bestBeforeDate:DateTime(2020,1,1));
      await tester.pumpWidget(wrap(api,locale,Scaffold(body:AddBatchSheet(product:api.product,entry:old)),boundary));
      await tester.pumpAndSettle();
      await fixture.screenshot(tester,boundary,'old-date-${locale.languageCode}-1440x900');
      Object? error;
      // The void UI callback drops an async assertion. Capture its zone error
      // without repairing the application or leaking it into the test runner.
      runZonedGuarded(()=>tester.widget<ActionChip>(find.widgetWithText(ActionChip,'2020-01-01')).onPressed!(),(value,stack)=>error=value);
      await tester.pump();expect(error,isNotNull);
      record('old-calendar-${locale.languageCode}',{'date':'2020-01-01','exception':error.toString().split('\n').take(3).join(' ')});
    });
    testWidgets('notification layout at 200 percent text $locale',(tester)async{
      await prepare(tester,const Size(360,800));final api=AuditApi(),boundary=GlobalKey(),errors=<String>[];
      final original=FlutterError.onError;
      try {
        FlutterError.onError=(details)=>errors.add(details.exceptionAsString());
        await tester.pumpWidget(wrap(api,locale,const NotificationsScreen(),boundary,scale:2));await tester.pumpAndSettle();
      } finally {FlutterError.onError=original;}
      record('notifications-large-text-${locale.languageCode}',{'width':360,'height':800,'scale':2,'errors':errors});
      await fixture.screenshot(tester,boundary,'notifications-${locale.languageCode}-360x800-text200');
    });
  }
}
