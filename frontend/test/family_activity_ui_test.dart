import 'dart:async';
import 'dart:io';
import 'dart:ui' as ui;
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:provider/provider.dart';
import 'package:vorrat/api/client.dart';
import 'package:vorrat/l10n/app_localizations.dart';
import 'package:vorrat/screens/household_activity_screen.dart';
import 'package:vorrat/screens/personal_preferences_screen.dart';
import 'package:vorrat/state/settings_provider.dart';

Map<String, dynamic> sample(
  int id, {
  String actor = 'alex',
  String kind = 'stock_consumed',
}) => {
  'id': id,
  'occurred_at': 1796000000000000 + id,
  'actor_name': actor,
  'actor_id': 'actor-fixture',
  'kind': kind,
  'product_id': 3,
  'batch_id': 5,
  'product_name': 'Synthetic milk · long household product name',
  'quantity': 0.5,
  'unit': 'l',
  'before': {'amount': 2.0, 'best_before_date': null},
  'after': {'amount': 1.5, 'best_before_date': '2030-01-02'},
  'source': 'interactive',
};

class FamilyApi extends ApiClient {
  FamilyApi() : super(SettingsProvider()) {
    currentUser = {
      'id': 1,
      'account_id': 'fixture-account',
      'username': 'alex',
    };
    sessionChecked = true;
    preferencesLoaded = true;
  }
  int reads = 0;
  String? selectedActor, selectedKind;
  String? selectedProduct;
  bool fail = false, empty = false;
  Completer<Map<String, dynamic>>? pending;
  final List<Map<String, String>> saves = [];
  @override
  Future<Map<String, dynamic>> householdActivity({
    String? cursor,
    String? actor,
    String? kind,
    String? product,
  }) async {
    reads++;
    selectedActor = actor;
    selectedKind = kind;
    selectedProduct = product;
    if (pending != null) return pending!.future;
    if (fail) throw ApiException(503, 'unavailable');
    return {
      'items': empty
          ? []
          : [
              sample(cursor == null ? 3 : 2),
              if (cursor == null)
                {...sample(1), 'actor_name': null, 'source': 'legacy'},
            ],
      'next_cursor': cursor == null && !empty ? 'older' : null,
    };
  }

  @override
  Future<List<Map<String, dynamic>>> activityOptions(
    String type, {
    String search = '',
  }) async => type == 'actors'
      ? [
          {'id': 'actor-fixture', 'name': 'alex'},
        ]
      : [
          {'id': 'product-fixture', 'name': 'Synthetic milk'},
        ];
  @override
  Future<void> loadPersonalPreferences() async {}
  @override
  Future<void> savePersonalPreferences(
    Map<String, String> changes, {
    bool reset = false,
  }) async {
    saves.add(changes);
    personalPreferences = reset
        ? {...ApiClient.defaultPreferences}
        : {...personalPreferences, ...changes};
    notifyListeners();
  }
}

Widget wrap(
  FamilyApi api,
  Widget screen,
  Locale locale, {
  GlobalKey? boundary,
}) => ChangeNotifierProvider<ApiClient>.value(
  value: api,
  child: RepaintBoundary(
    key: boundary,
    child: MaterialApp(
      debugShowCheckedModeBanner: false,
      locale: locale,
      theme: ThemeData(useMaterial3: true, fontFamily: 'Roboto', fontFamilyFallback: const ['ScreenshotFallback']),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: screen,
    ),
  ),
);

void main() {
  for (final locale in AppLocalizations.supportedLocales) {
    testWidgets(
      'mobile timeline attributes changes, unknown legacy actors and pagination ($locale)',
      (tester) async {
        tester.view.physicalSize = const Size(390, 844);
        tester.view.devicePixelRatio = 1;
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);
        final api = FamilyApi(), boundary = GlobalKey();
        final directory = Platform.environment['SCREENSHOT_DIR'];
        if (directory != null) {
          await tester.runAsync(() async {
            final root =
                Platform.environment['FLUTTER_ROOT'] ?? '/sdks/flutter';
            final loader = FontLoader('Roboto')
              ..addFont(
                Future.value(
                  ByteData.sublistView(
                    await File(
                      '$root/bin/cache/artifacts/material_fonts/Roboto-Regular.ttf',
                    ).readAsBytes(),
                  ),
                ),
              );
            await loader.load();
            for (final font in {
              'MaterialIcons': '$root/bin/cache/artifacts/material_fonts/MaterialIcons-Regular.otf',
              'ScreenshotFallback': '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
            }.entries) {
              final icons = FontLoader(font.key)..addFont(Future.value(ByteData.sublistView(await File(font.value).readAsBytes())));
              await icons.load();
            }
          });
        }
        await tester.pumpWidget(
          wrap(
            api,
            const HouseholdActivityScreen(),
            locale,
            boundary: boundary,
          ),
        );
        await tester.pumpAndSettle();
        final l10n = AppLocalizations.of(
          tester.element(find.byType(HouseholdActivityScreen)),
        )!;
        expect(find.text('alex'), findsOneWidget);
        expect(find.text(l10n.activityUnknownActor), findsOneWidget);
        expect(find.text(l10n.activityLegacy), findsOneWidget);
        expect(find.byType(CircleAvatar), findsNWidgets(2));
        if (directory != null) {
          await tester.runAsync(() async {
            final image =
                await (boundary.currentContext!.findRenderObject()
                        as RenderRepaintBoundary)
                    .toImage();
            final bytes = await image.toByteData(
              format: ui.ImageByteFormat.png,
            );
            await File(
              '$directory/issue6-activity-${locale.languageCode}.png',
            ).writeAsBytes(bytes!.buffer.asUint8List());
          });
        }
        await tester.ensureVisible(find.text(l10n.activityMore));
        await tester.tap(find.text(l10n.activityMore));
        await tester.pumpAndSettle();
        expect(api.reads, 2);
        expect(find.text('alex'), findsNWidgets(2));
        expect(tester.takeException(), isNull);
      },
    );

    testWidgets(
      'personal settings are localized, account-scoped and resettable on a small screen ($locale)',
      (tester) async {
        tester.view.physicalSize = const Size(320, 568);
        tester.view.devicePixelRatio = 1;
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);
        final api = FamilyApi();
        await tester.pumpWidget(
          wrap(api, const PersonalPreferencesScreen(), locale),
        );
        await tester.pumpAndSettle();
        expect(find.byType(DropdownButtonFormField<String>), findsNWidgets(4));
        final l10n = AppLocalizations.of(
          tester.element(find.byType(PersonalPreferencesScreen)),
        )!;
        await tester.tap(find.byType(DropdownButtonFormField<String>).first);
        await tester.pumpAndSettle();
        await tester.tap(find.text(l10n.nameLabel).last);
        await tester.pumpAndSettle();
        expect(api.saves.last, {'sort': 'name'});
        await tester.ensureVisible(find.text(l10n.resetPersonalPreferences));
        await tester.tap(find.text(l10n.resetPersonalPreferences));
        await tester.pumpAndSettle();
        expect(api.personalPreferences, ApiClient.defaultPreferences);
        expect(tester.takeException(), isNull);
      },
    );
  }

  testWidgets(
    'activity filters reach the server and pagination resets on filter changes',
    (tester) async {
      final api = FamilyApi();
      await tester.pumpWidget(
        wrap(api, const HouseholdActivityScreen(), const Locale('en')),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.byType(ExpansionTile));
      await tester.pumpAndSettle();
      await tester.ensureVisible(
        find.byType(DropdownButtonFormField<String>).first,
      );
      await tester.tap(find.byType(DropdownButtonFormField<String>).first);
      await tester.pumpAndSettle();
      await tester.tap(find.text('alex').last);
      await tester.pumpAndSettle();
      expect(api.selectedActor, 'actor-fixture');
      expect(api.reads, 2);
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets('activity loading, failure/retry and empty states do not poll', (
    tester,
  ) async {
    final api = FamilyApi()..pending = Completer<Map<String, dynamic>>();
    await tester.pumpWidget(
      wrap(api, const HouseholdActivityScreen(), const Locale('en')),
    );
    await tester.pump();
    expect(find.byType(LinearProgressIndicator), findsOneWidget);
    api.pending!.completeError(ApiException(503, 'unavailable'));
    api.pending = null;
    api.empty = true;
    await tester.pumpAndSettle();
    expect(
      find.text('Activity could not be loaded. Please try again.'),
      findsOneWidget,
    );
    await tester.tap(find.text('Retry'));
    await tester.pumpAndSettle();
    expect(find.text('No matching household activity yet.'), findsOneWidget);
    await tester.pump(const Duration(minutes: 5));
    expect(api.reads, 2);
  });
}
