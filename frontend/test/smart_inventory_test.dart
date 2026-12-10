import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:ui' as ui;
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:image_picker/image_picker.dart';
import 'package:provider/provider.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:vorrat/api/client.dart';
import 'package:vorrat/l10n/app_localizations.dart';
import 'package:vorrat/models/models.dart';
import 'package:vorrat/screens/notifications_screen.dart';
import 'package:vorrat/state/settings_provider.dart';
import 'package:vorrat/widgets/date_assistance.dart';

final suggestions = <Map<String, dynamic>>[
  {
    'date': '2028-01-01',
    'year': 2028,
    'month': 1,
    'kind': 'production',
    'precision': 'day',
    'selectable': false,
    'raw': 'MFG 01.01.2028',
  },
  {
    'date': null,
    'year': 2028,
    'month': 2,
    'kind': 'best_before',
    'precision': 'month',
    'selectable': true,
    'raw': 'MHD 02/2028',
  },
  {
    'date': '2028-03-02',
    'year': 2028,
    'month': 3,
    'kind': 'best_before',
    'precision': 'day',
    'selectable': true,
    'ambiguous': true,
    'raw': 'MHD 02/03/2028',
  },
  {
    'date': '2028-02-03',
    'year': 2028,
    'month': 2,
    'kind': 'best_before',
    'precision': 'day',
    'selectable': true,
    'ambiguous': true,
    'raw': 'MHD 02/03/2028',
  },
];

class SmartApi extends ApiClient {
  SmartApi() : super(SettingsProvider()) {
    currentUser = {'account_id': 'synthetic-account', 'username': 'fixture'};
    sessionChecked = true;
  }
  final preferences = <String, dynamic>{
    'enabled': true,
    'expiring': true,
    'expired': true,
    'low_stock': true,
  };
  List<Map<String, dynamic>> events = [
    {
      'event_id': 'a' * 32,
      'kind': 'expiring',
      'created_at': 1800000000,
      'snapshot': {
        'product_name': 'Synthetic family milk',
        'quantity': 2,
        'unit': 'l',
        'date': '2028-03-02',
        'date_kind': 'best_before',
        'location': 'Synthetic pantry',
      },
    },
  ];
  int reads = 0, acks = 0;
  Completer<Map<String, dynamic>>? delayedOcr, delayedPreferences;
  String? draft;
  @override
  Future<Map<String, dynamic>> ocrDraft(
    List<int> bytes,
    String filename,
    String draft,
  ) async {
    this.draft = draft;
    return delayedOcr!.future;
  }

  @override
  Future<Map<String, dynamic>> notificationPreferences() async =>
      delayedPreferences == null
      ? {...preferences}
      : delayedPreferences!.future;
  @override
  Future<void> saveNotificationPreferences(Map<String, bool> changes) async {
    preferences.addAll(changes);
  }

  @override
  Future<AppSettingsData> getSettings() async => AppSettingsData(
    expiringSoonDays: 3,
    currency: 'EUR',
    notificationsEnabled: true,
  );
  @override
  Future<Map<String, dynamic>> notificationEvents({int? after}) async {
    reads++;
    return {
      'items': [...events],
      'next_cursor': null,
    };
  }

  @override
  Future<void> acknowledgeNotification(String id) async {
    expect(id, 'a' * 32);
    acks++;
    events = [];
  }
}

Widget wrap(
  ApiClient api,
  Locale locale,
  Widget child, {
  GlobalKey? boundary,
}) => ChangeNotifierProvider<ApiClient>.value(
  value: api,
  child: RepaintBoundary(
    key: boundary,
    child: MaterialApp(
      debugShowCheckedModeBanner: false,
      locale: locale,
      theme: ThemeData(
        useMaterial3: true,
        fontFamily: 'Roboto',
        fontFamilyFallback: const ['ScreenshotFallback'],
      ),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: child,
    ),
  ),
);

Future<void> fonts(WidgetTester tester) async {
  if (Platform.environment['SCREENSHOT_DIR'] == null) return;
  await tester.runAsync(() async {
    final root = Platform.environment['FLUTTER_ROOT'] ?? '/sdks/flutter';
    for (final font in {
      'Roboto': '$root/bin/cache/artifacts/material_fonts/Roboto-Regular.ttf',
      'MaterialIcons':
          '$root/bin/cache/artifacts/material_fonts/MaterialIcons-Regular.otf',
      'ScreenshotFallback': '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
    }.entries) {
      final loader = FontLoader(font.key)
        ..addFont(
          Future.value(
            ByteData.sublistView(await File(font.value).readAsBytes()),
          ),
        );
      await loader.load();
    }
  });
}

Future<void> screenshot(
  WidgetTester tester,
  GlobalKey boundary,
  String name,
) async {
  final directory = Platform.environment['SCREENSHOT_DIR'];
  if (directory == null) return;
  await tester.runAsync(() async {
    final image =
        await (boundary.currentContext!.findRenderObject()
                as RenderRepaintBoundary)
            .toImage();
    final bytes = await image.toByteData(format: ui.ImageByteFormat.png);
    await File(
      '$directory/$name.png',
    ).writeAsBytes(bytes!.buffer.asUint8List());
  });
}

void main() {
  setUp(() => SharedPreferences.setMockInitialValues({}));
  for (final locale in AppLocalizations.supportedLocales) {
    testWidgets(
      'candidate review is localized, rejects invalid days and requires explicit confirmation ($locale)',
      (tester) async {
        tester.view.physicalSize = const Size(390, 844);
        tester.view.devicePixelRatio = 1;
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);
        await fonts(tester);
        final api = SmartApi(), boundary = GlobalKey();
        DateSelection? applied;
        await tester.pumpWidget(
          wrap(
            api,
            locale,
            Scaffold(
              body: Builder(
                builder: (context) => TextButton(
                  onPressed: () async {
                    applied = await chooseDate(
                      context,
                      suggestions,
                      previousDate: '2027-12-31',
                    );
                  },
                  child: const Text('Review'),
                ),
              ),
            ),
            boundary: boundary,
          ),
        );
        await tester.tap(find.text('Review'));
        await tester.pumpAndSettle();
        final l10n = AppLocalizations.of(
          tester.element(find.byType(AlertDialog)),
        )!;
        expect(applied, isNull);
        await screenshot(tester, boundary, 'issue7-ocr-${locale.languageCode}');
        await tester.tap(find.textContaining('2028-02 ·').first);
        await tester.pumpAndSettle();
        expect(
          tester
              .widget<FilledButton>(
                find.widgetWithText(FilledButton, l10n.smartConfirmDate),
              )
              .onPressed,
          isNull,
        );
        await tester.enterText(find.byType(TextField), '2028-02-31');
        await tester.pump();
        expect(
          tester
              .widget<FilledButton>(
                find.widgetWithText(FilledButton, l10n.smartConfirmDate),
              )
              .onPressed,
          isNull,
        );
        await tester.enterText(find.byType(TextField), '2028-02-29');
        await tester.pump();
        expect(applied, isNull);
        await tester.tap(find.text(l10n.smartConfirmDate));
        await tester.pumpAndSettle();
        expect(applied!.date, DateTime(2028, 2, 29));
        expect(applied!.kind, 'best_before');
      },
    );
    testWidgets(
      'notification preferences, acknowledgement and manual refresh are localized without polling ($locale)',
      (tester) async {
        tester.view.physicalSize = const Size(390, 844);
        tester.view.devicePixelRatio = 1;
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);
        await fonts(tester);
        final api = SmartApi(), boundary = GlobalKey();
        await tester.pumpWidget(
          wrap(api, locale, const NotificationsScreen(), boundary: boundary),
        );
        await tester.pumpAndSettle();
        final l10n = AppLocalizations.of(
          tester.element(find.byType(NotificationsScreen)),
        )!;
        expect(api.reads, 1);
        await tester.pump(const Duration(minutes: 5));
        expect(api.reads, 1);
        await tester.ensureVisible(find.text('Synthetic family milk'));
        await tester.pumpAndSettle();
        await screenshot(
          tester,
          boundary,
          'issue7-notifications-${locale.languageCode}',
        );
        await tester.tap(find.byTooltip(l10n.smartAcknowledge));
        await tester.pumpAndSettle();
        expect(api.acks, 1);
        expect(find.text('Synthetic family milk'), findsNothing);
      },
    );
  }
  for (final transition in ['identity', 'cancel', 'target']) {
    testWidgets('delayed OCR result cannot survive $transition transition', (
      tester,
    ) async {
      final api = SmartApi()..delayedOcr = Completer<Map<String, dynamic>>();
      DateSelection? selected;
      Widget child(String target) => Scaffold(
        body: DateAssistance(
          key: ValueKey(target),
          value: null,
          onSelected: (value) => selected = value,
          picker: (_) async =>
              XFile.fromData(Uint8List.fromList([137,80,78,71,13,10,26,10]), name: 'label.png'),
        ),
      );
      await tester.pumpWidget(wrap(api, const Locale('en'), child('old')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Read expiry label (OCR)'));
      await tester.pump();
      await tester.pump();
      expect(api.draft, isNotNull);
      if (transition == 'identity') {
        api.clearAuthentication();
      } else if (transition == 'cancel') {
        await tester.tap(find.text('Cancel'));
        await tester.pump();
      } else {
        await tester.pumpWidget(wrap(api, const Locale('en'), child('new')));
        await tester.pump();
      }
      api.delayedOcr!.complete({
        'draft_uuid': api.draft,
        'candidates': suggestions,
      });
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 100));
      expect(find.byType(AlertDialog), findsNothing);
      expect(selected, isNull);
    });
  }
  testWidgets('cancel and picker denial preserve manual fallback', (
    tester,
  ) async {
    final api = SmartApi();
    DateSelection? selected;
    await tester.pumpWidget(
      wrap(
        api,
        const Locale('en'),
        Scaffold(
          body: DateAssistance(
            value: null,
            onSelected: (value) => selected = value,
            picker: (_) async => throw PlatformException(code: 'camera_denied'),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('Read expiry label (OCR)'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Recognition unavailable'), findsOneWidget);
    expect(selected, isNull);
    expect(
      tester.widget<OutlinedButton>(find.byType(OutlinedButton)).onPressed,
      isNotNull,
    );
  });
  testWidgets(
    'stale private notification preferences cannot render a new identity feed',
    (tester) async {
      final api = SmartApi()
        ..delayedPreferences = Completer<Map<String, dynamic>>();
      await tester.pumpWidget(
        wrap(api, const Locale('en'), const NotificationsScreen()),
      );
      await tester.pump();
      api.clearAuthentication();
      api.delayedPreferences!.complete({...api.preferences});
      await tester.pump();
      await tester.pump();
      expect(api.reads, 0);
      expect(find.text('Synthetic family milk'), findsNothing);
    },
  );
  test(
    'structured GS1 uses a canonical local lookup and carries dates without applying them',
    () async {
      final settings = SettingsProvider();
      await settings.setServerUrl('https://household.example');
      final requests = <String>[];
      final api = ApiClient(
        settings,
        client: MockClient((request) async {
          requests.add('${request.method} ${request.url.path}');
          if (request.url.path == '/api/barcode/interpret') {
            return http.Response(
              jsonEncode({
                'barcode': '4006381333931',
                'candidates': suggestions,
                'lot': 'LOT-X',
              }),
              200,
            );
          }
          return http.Response(
            jsonEncode({
              'source': 'local',
              'product': {'id': 1, 'name': 'Milk'},
            }),
            200,
          );
        }),
      );
      final result = await api.lookupBarcode('(01)04006381333931(15)280229');
      expect(requests, [
        'POST /api/barcode/interpret',
        'GET /api/barcode/4006381333931',
      ]);
      expect(result.dateCandidates, suggestions);
      expect(result.lot, 'LOT-X');
      requests.clear();
      await api.lookupBarcode('4006381333931');
      expect(requests, ['GET /api/barcode/4006381333931']);
      api.dispose();
    },
  );
}
