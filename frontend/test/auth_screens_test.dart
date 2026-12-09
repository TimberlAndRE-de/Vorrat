import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:provider/provider.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:vorrat/api/client.dart';
import 'package:vorrat/l10n/app_localizations.dart';
import 'package:vorrat/main.dart';
import 'package:vorrat/screens/account_screen.dart';
import 'package:vorrat/screens/login_screen.dart';
import 'package:vorrat/state/settings_provider.dart';
import 'package:vorrat/state/scan_history.dart';
import 'package:vorrat/state/scan_queue.dart';

class TestAuthApi extends ApiClient {
  int attempts = 0;
  int creates = 0;
  TestAuthApi(super.settings, {bool admin = false, bool signedIn = false}) {
    sessionChecked = true;
    if (signedIn) {
      currentUser = {'id': 1, 'username': 'fixture-admin', 'is_admin': admin};
    }
  }
  @override
  Future<void> login(String username, String password) async {
    attempts++;
    throw ApiException(401, '{"detail":"invalid_credentials"}');
  }

  @override
  Future<List<Map<String, dynamic>>> users() async => [
    {'id': 1, 'username': 'fixture-admin', 'is_admin': true, 'is_active': true},
  ];
  @override
  Future<void> createUser(String name, String password, bool admin) async {
    creates++;
  }
  void markUnverified() { sessionChecked = false; notifyListeners(); }
}

Widget wrap(
  SettingsProvider settings,
  TestAuthApi api,
  Widget screen,
  Locale locale,
) => MultiProvider(
  providers: [
    ChangeNotifierProvider.value(value: settings),
    ChangeNotifierProvider<ApiClient>.value(value: api),
  ],
  child: MaterialApp(
    locale: locale,
    localizationsDelegates: AppLocalizations.localizationsDelegates,
    supportedLocales: AppLocalizations.supportedLocales,
    home: screen,
  ),
);

void main() {
  setUp(() => SharedPreferences.setMockInitialValues({}));
  for (final locale in AppLocalizations.supportedLocales) {
    testWidgets(
      'login is localized, conceals password and reports generic failure ($locale)',
      (tester) async {
        tester.view.physicalSize = const Size(320, 568);
        tester.view.devicePixelRatio = 1;
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);
        final settings = SettingsProvider();
        final api = TestAuthApi(settings);
        await tester.pumpWidget(
          wrap(settings, api, const LoginScreen(), locale),
        );
        await tester.pumpAndSettle();
        final context = tester.element(find.byType(LoginScreen));
        final l10n = AppLocalizations.of(context)!;
        final fields = tester
            .widgetList<TextField>(find.byType(TextField))
            .toList();
        expect(fields.last.obscureText, isTrue);
        expect(find.text(l10n.authLoginHint), findsOneWidget);
        expect(find.text(l10n.authCreateUser), findsNothing);
        await tester.enterText(find.byType(TextField).at(1), 'admin');
        await tester.enterText(
          find.byType(TextField).at(2),
          'incorrect-password',
        );
        await tester.ensureVisible(find.byType(FilledButton));
        await tester.tap(find.byType(FilledButton));
        await tester.pumpAndSettle();
        expect(api.attempts, 1);
        expect(find.text(l10n.authInvalidCredentials), findsOneWidget);
        expect(tester.takeException(), isNull);
      },
    );

    testWidgets(
      'member account has password and logout actions without user administration ($locale)',
      (tester) async {
        final settings = SettingsProvider();
        final api = TestAuthApi(settings, signedIn: true);
        await tester.pumpWidget(
          wrap(settings, api, const AccountScreen(), locale),
        );
        await tester.pumpAndSettle();
        final l10n = AppLocalizations.of(
          tester.element(find.byType(AccountScreen)),
        )!;
        expect(find.text(l10n.authChangePassword), findsOneWidget);
        expect(find.text(l10n.authLogoutAll), findsOneWidget);
        expect(find.text(l10n.authCreateUser), findsNothing);
      },
    );

    testWidgets(
      'administrator account creation validates passwords before sending ($locale)',
      (tester) async {
        final settings = SettingsProvider();
        final api = TestAuthApi(settings, signedIn: true, admin: true);
        await tester.pumpWidget(
          wrap(settings, api, const AccountScreen(), locale),
        );
        await tester.pumpAndSettle();
        final l10n = AppLocalizations.of(
          tester.element(find.byType(AccountScreen)),
        )!;
        expect(find.text('fixture-admin'), findsNWidgets(2));
        await tester.tap(find.text(l10n.authCreateUser));
        await tester.pumpAndSettle();
        await tester.enterText(find.byType(TextFormField).at(0), 'new-member');
        await tester.enterText(find.byType(TextFormField).at(1), 'short');
        await tester.enterText(find.byType(TextFormField).at(2), 'different');
        await tester.tap(
          find.descendant(
            of: find.byType(AlertDialog),
            matching: find.byType(FilledButton),
          ),
        );
        await tester.pumpAndSettle();
        expect(find.text(l10n.authPasswordLength), findsOneWidget);
        expect(find.text(l10n.authPasswordsDiffer), findsOneWidget);
        expect(api.creates, 0);
        await tester.tap(find.text(l10n.cancelButton));
        await tester.pumpAndSettle();
        await tester.pump(const Duration(milliseconds: 350));
      },
    );
  }

  testWidgets('anonymous boot cannot render the shared inventory', (
    tester,
  ) async {
    final settings = SettingsProvider();
    final api = TestAuthApi(settings);
    await tester.pumpWidget(
      VorratApp(
        settings: settings,
        scanQueue: ScanQueue(),
        scanHistory: ScanHistory(),
        api: api,
      ),
    );
    await tester.pumpAndSettle();
    expect(find.byType(LoginScreen), findsOneWidget);
    expect(find.byType(HomeShell), findsNothing);
  });

  testWidgets('session loss removes pushed routes and returns to login', (
    tester,
  ) async {
    final settings = SettingsProvider();
    final api = TestAuthApi(settings, signedIn: true);
    await tester.pumpWidget(
      VorratApp(
        settings: settings,
        scanQueue: ScanQueue(),
        scanHistory: ScanHistory(),
        api: api,
      ),
    );
    await tester.pump();
    final context = tester.element(find.byType(HomeShell));
    Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (_) => const Scaffold(body: Text('private route')),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('private route'), findsOneWidget);
    api.clearAuthentication();
    await tester.pumpAndSettle();
    expect(find.text('private route'), findsNothing);
    expect(find.byType(LoginScreen), findsOneWidget);
  });

  testWidgets('unverified resumed session blocks pushed private routes without logging out', (tester) async {
    final settings = SettingsProvider();
    final api = TestAuthApi(settings, signedIn: true);
    await tester.pumpWidget(VorratApp(settings: settings, scanQueue: ScanQueue(), scanHistory: ScanHistory(), api: api));
    await tester.pump();
    Navigator.of(tester.element(find.byType(HomeShell))).push(MaterialPageRoute<void>(
      builder: (_) => const Scaffold(body: Text('private route'))));
    await tester.pumpAndSettle();
    api.markUnverified();
    await tester.pumpAndSettle();
    expect(find.text('private route'), findsNothing);
    expect(find.text('Retry'), findsOneWidget);
    expect(find.byType(LoginScreen), findsNothing);
    expect(api.currentUser, isNotNull);
  });
}
