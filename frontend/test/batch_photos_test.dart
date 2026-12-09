import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:ui' as ui;
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:provider/provider.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:vorrat/api/client.dart';
import 'package:vorrat/l10n/app_localizations.dart';
import 'package:vorrat/screens/batch_photos_screen.dart';
import 'package:vorrat/state/settings_provider.dart';

final fixture = base64Decode(
  'iVBORw0KGgoAAAANSUhEUgAAAAQAAAAECAIAAAAmkwkpAAAAEUlEQVR4nGP4z8AARwgWXg4ArpMP8aaUSCMAAAAASUVORK5CYII=',
);
final labelFixture = File('test/fixtures/batch-label.png').readAsBytesSync();

class PhotoApi extends ApiClient {
  PhotoApi() : super(SettingsProvider()) {
    currentUser = {'account_id': 'synthetic'};
    sessionChecked = true;
  }
  List<Map<String, dynamic>> photos = [
    {
      'id': 'a' * 32,
      'stock_id': 7,
      'caption': 'Synthetic expiry label',
      'purpose': 'expiry',
      'url': '/api/batch-photos/${'a' * 32}/image',
      'thumbnail_url': '/api/batch-photos/${'a' * 32}/thumbnail',
    },
    {
      'id': 'b' * 32,
      'stock_id': 7,
      'caption': 'Synthetic batch packaging',
      'purpose': 'general',
      'url': '/api/batch-photos/${'b' * 32}/image',
      'thumbnail_url': '/api/batch-photos/${'b' * 32}/thumbnail',
    },
  ];
  int uploads = 0, deletes = 0;
  String? purpose;
  bool fail = false;
  Completer<List<Map<String, dynamic>>>? delayed;
  @override
  Future<List<Map<String, dynamic>>> batchPhotos(int id, {String? owner}) async {
    if (delayed != null) return delayed!.future;
    if (fail) throw StateError('unavailable');
    return [...photos];
  }

  @override
  Future<List<Map<String, dynamic>>> legacyPhotos(int product, {String? owner}) async => [];
  @override
  Future<Uint8List> loadImage(String url) async => labelFixture;
  @override
  Future<Map<String, dynamic>> uploadBatchPhoto(
    int id, {
    required List<int> bytes,
    required String filename,
    String caption = '',
    String purpose = 'general',
    String? owner,
    void Function(double)? onProgress,
  }) async {
    expect(id, 7);
    expect(bytes, fixture);
    uploads++;
    this.purpose = purpose;
    onProgress?.call(0.5);
    onProgress?.call(1);
    return {};
  }

  @override
  Future<void> deleteBatchPhoto(int id, String photo, {String? owner}) async {
    expect(id, 7);
    deletes++;
    photos.removeWhere((p) => p['id'] == photo);
  }
}

Widget app(PhotoApi api, Locale locale, Widget screen, {GlobalKey? boundary}) =>
    ChangeNotifierProvider<ApiClient>.value(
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
          home: screen,
        ),
      ),
    );

void main() {
  for (final locale in AppLocalizations.supportedLocales) {
    testWidgets(
      'mobile batch collection, zoom, confirmed deletion and localization ($locale)',
      (tester) async {
        tester.view.physicalSize = const Size(390, 844);
        tester.view.devicePixelRatio = 1;
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);
        final api = PhotoApi(), boundary = GlobalKey();
        final directory = Platform.environment['SCREENSHOT_DIR'];
        if (directory != null) {
          await tester.runAsync(() async {
            final root =
                Platform.environment['FLUTTER_ROOT'] ?? '/sdks/flutter';
            for (final font in {
              'Roboto':
                  '$root/bin/cache/artifacts/material_fonts/Roboto-Regular.ttf',
              'MaterialIcons':
                  '$root/bin/cache/artifacts/material_fonts/MaterialIcons-Regular.otf',
              'ScreenshotFallback':
                  '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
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
        await tester.pumpWidget(
          app(
            api,
            locale,
            const BatchPhotosScreen(stockId: 7, productId: 3),
            boundary: boundary,
          ),
        );
        await tester.pumpAndSettle();
        await tester.runAsync(() => precacheImage(MemoryImage(labelFixture), tester.element(find.byType(BatchPhotosScreen))));
        await tester.pumpAndSettle();
        final l10n = AppLocalizations.of(
          tester.element(find.byType(BatchPhotosScreen)),
        )!;
        expect(find.text('Synthetic expiry label'), findsOneWidget);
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
              '$directory/issue8-batch-photos-${locale.languageCode}.png',
            ).writeAsBytes(bytes!.buffer.asUint8List());
          });
        }
        final preview = find.byKey(ValueKey('view-photo-${'a'*32}'));
        await tester.ensureVisible(preview);
        await tester.tap(preview);
        await tester.pumpAndSettle();
        expect(find.byType(InteractiveViewer), findsOneWidget);
        await tester.tap(find.byType(BackButton));
        await tester.pumpAndSettle();
        final remove = find.byTooltip(l10n.removeButton).first;
        await tester.ensureVisible(remove);
        await tester.tap(remove);
        await tester.pumpAndSettle();
        await tester.tap(find.text(l10n.cancelButton));
        await tester.pumpAndSettle();
        expect(api.deletes, 0);
        await tester.tap(remove);
        await tester.pumpAndSettle();
        await tester.tap(find.text(l10n.removeButton).last);
        await tester.pumpAndSettle();
        expect(api.deletes, 1);
      },
    );
  }
  testWidgets(
    'original frame requires explicit upload and cancellation stores nothing',
    (tester) async {
      final api = PhotoApi()..photos = [];
      await tester.pumpWidget(
        app(
          api,
          const Locale('en'),
          BatchPhotosScreen(stockId: 7, productId: 3, scanFrame: fixture),
        ),
      );
      await tester.pumpAndSettle();
      expect(api.uploads, 0);
      await tester.ensureVisible(find.text('Attach to this batch'));
      await tester.tap(find.text('Attach to this batch'));
      await tester.pumpAndSettle();
      expect(api.uploads, 1);
      expect(api.purpose, 'scan');
      await tester.pumpWidget(const SizedBox());
      final cancelled = PhotoApi()..photos = [];
      await tester.pumpWidget(
        app(
          cancelled,
          const Locale('en'),
          BatchPhotosScreen(stockId: 7, productId: 3, scanFrame: fixture),
        ),
      );
      await tester.pumpAndSettle();
      await tester.ensureVisible(find.text('Cancel'));
      await tester.tap(find.text('Cancel'));
      await tester.pumpAndSettle();
      expect(cancelled.uploads, 0);
      expect(find.text('Attach to this batch'), findsNothing);
    },
  );
  testWidgets('picker denial and cancellation never attach photos', (
    tester,
  ) async {
    final api = PhotoApi();
    await tester.pumpWidget(
      app(
        api,
        const Locale('en'),
        BatchPhotosScreen(
          stockId: 7,
          productId: 3,
          picker: (_) async => throw PlatformException(code: 'camera_denied'),
        ),
      ),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.byIcon(Icons.camera_alt));
    await tester.pumpAndSettle();
    expect(find.textContaining('Photo operation failed'), findsOneWidget);
    expect(api.uploads, 0);
    await tester.pumpWidget(const SizedBox());
    await tester.pumpWidget(
      app(
        api,
        const Locale('en'),
        BatchPhotosScreen(stockId: 7, productId: 3, picker: (_) async => null),
      ),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.byIcon(Icons.photo_library));
    await tester.pumpAndSettle();
    expect(api.uploads, 0);
  });
  testWidgets('delayed collection cannot render after identity change', (
    tester,
  ) async {
    final pending = Completer<List<Map<String, dynamic>>>(), api = PhotoApi();
    api.delayed = pending;
    await tester.pumpWidget(
      app(
        api,
        const Locale('en'),
        const BatchPhotosScreen(stockId: 7, productId: 3),
      ),
    );
    await tester.pump();
    api.clearAuthentication();
    pending.complete(api.photos);
    await tester.pump();
    await tester.pump();
    expect(find.text('Synthetic expiry label'), findsNothing);
  });
  test(
    'scan retention is opt-in device configuration without image persistence',
    () async {
      SharedPreferences.setMockInitialValues({});
      final settings = SettingsProvider();
      await settings.load();
      expect(settings.retainScanPhotos, isFalse);
      await settings.setRetainScanPhotos(true);
      final reopened = SettingsProvider();
      await reopened.load();
      expect(reopened.retainScanPhotos, isTrue);
      expect((await SharedPreferences.getInstance()).getKeys(), {
        'retain_scan_photos',
      });
    },
  );
}
