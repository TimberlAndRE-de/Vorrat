import 'navigation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:provider/provider.dart';

import 'api/client.dart';
import 'screens/login_screen.dart';
import 'l10n/app_localizations.dart';
import 'screens/scan_screen.dart';
import 'screens/settings_screen.dart';
import 'screens/household_activity_screen.dart';
import 'screens/shopping_list_screen.dart';
import 'screens/stock_overview_screen.dart';
import 'state/scan_history.dart';
import 'state/scan_queue.dart';
import 'state/settings_provider.dart';
import 'state/stock_provider.dart';

// One deliberate theme for both brightnesses (#199) -- the M3 seed defaults
// left surfaces flat (near-black in dark mode with no layering) and every
// text field/dialog relying on Flutter's bare OutlineInputBorder. Filled,
// tonal surfaces give the filter row and cards a visible base to sit on.
ThemeData _buildTheme(Brightness brightness) {
  final colorScheme = ColorScheme.fromSeed(
    seedColor: Colors.teal,
    brightness: brightness,
  );
  return ThemeData(
    colorScheme: colorScheme,
    scaffoldBackgroundColor: colorScheme.surface,
    appBarTheme: AppBarThemeData(
      backgroundColor: colorScheme.surface,
      scrolledUnderElevation: 0,
    ),
    inputDecorationTheme: InputDecorationTheme(
      filled: true,
      fillColor: colorScheme.surfaceContainerHighest,
      border: OutlineInputBorder(
        borderRadius: BorderRadius.circular(12),
        borderSide: BorderSide.none,
      ),
    ),
    cardTheme: CardThemeData(
      color: colorScheme.surfaceContainer,
      elevation: 0,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
    ),
    chipTheme: ChipThemeData(
      backgroundColor: colorScheme.surfaceContainerHighest,
      selectedColor: colorScheme.secondaryContainer,
      shape: const StadiumBorder(),
      side: BorderSide.none,
    ),
    navigationBarTheme: NavigationBarThemeData(
      backgroundColor: colorScheme.surfaceContainer,
    ),
    snackBarTheme: SnackBarThemeData(
      backgroundColor: colorScheme.inverseSurface,
      contentTextStyle: TextStyle(color: colorScheme.onInverseSurface),
      actionTextColor: colorScheme.inversePrimary,
      behavior: SnackBarBehavior.floating,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
    ),
  );
}

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  final settings = SettingsProvider();
  await settings.load();
  final scanQueue = ScanQueue();
  await scanQueue.load();
  final scanHistory = ScanHistory();
  await scanHistory.load();
  runApp(
    VorratApp(
      settings: settings,
      scanQueue: scanQueue,
      scanHistory: scanHistory,
    ),
  );
}

class VorratApp extends StatelessWidget {
  final SettingsProvider settings;
  final ScanQueue scanQueue;
  final ScanHistory scanHistory;
  final ApiClient? api;

  const VorratApp({
    super.key,
    required this.settings,
    required this.scanQueue,
    required this.scanHistory,
    this.api,
  });

  @override
  Widget build(BuildContext context) {
    return MultiProvider(
      providers: [
        ChangeNotifierProvider.value(value: settings),
        ChangeNotifierProvider.value(value: scanQueue),
        ChangeNotifierProvider.value(value: scanHistory),
        ChangeNotifierProxyProvider<SettingsProvider, ApiClient>(
          create: (_) => api ?? ApiClient(settings),
          update: (_, settings, previous) =>
              previous ?? api ?? ApiClient(settings),
        ),
        ChangeNotifierProxyProvider<ApiClient, StockProvider>(
          create: (context) => StockProvider(context.read<ApiClient>()),
          update: (_, api, previous) {
            if (previous?.identityVersion != api.identityVersion) {
              return StockProvider(api);
            }
            previous!.syncPersonalPreferences();
            return previous;
          },
        ),
      ],
      child: Builder(
        builder: (context) {
          final client = context.watch<ApiClient>();
          client.ensurePersonalPreferences();
          final server = Uri.base.resolve(
            settings.serverUrl.isEmpty ? '/' : settings.serverUrl,
          );
          final origin = ['https', 'http'].contains(server.scheme)
              ? server.origin
              : 'unconfigured';
          final identity = client.currentUser != null
              ? '$origin:${client.currentUser!['account_id'] ?? '${client.currentUser!['id']}:${client.currentUser!['username']}'}'
              : null;
          scanQueue.selectIdentity(identity);
          scanHistory.selectIdentity(identity);
          return NavigationApplication(
            key: ValueKey(context.watch<ApiClient>().identityVersion),
            title: 'Vorrat',
            localizationsDelegates: AppLocalizations.localizationsDelegates,
            supportedLocales: AppLocalizations.supportedLocales,
            theme: _buildTheme(Brightness.light),
            darkTheme: _buildTheme(Brightness.dark),
            themeMode: switch (client.personalPreferences['appearance']) {
              'light' => ThemeMode.light,
              'dark' => ThemeMode.dark,
              _ => ThemeMode.system,
            },
            locale: switch (client.personalPreferences['language']) {
              'de' => const Locale('de'),
              'en' => const Locale('en'),
              _ => null,
            },
            builder: (context, child) {
              final blocked =
                  client.currentUser != null && !client.sessionChecked;
              final l10n = AppLocalizations.of(context)!;
              return SessionActivity(
                child: Stack(
                  children: [
                    Offstage(offstage: blocked, child: child!),
                    if (blocked)
                      Scaffold(
                        body: Center(
                          child: client.sessionLoading
                              ? const CircularProgressIndicator()
                              : Column(
                                  mainAxisSize: MainAxisSize.min,
                                  children: [
                                    Text(l10n.authConnectionRequired),
                                    FilledButton(
                                      onPressed: () async {
                                        try {
                                          await client.loadSession();
                                        } catch (_) {
                                          /* Remain locked; retry remains available. */
                                        }
                                      },
                                      child: Text(l10n.authRetry),
                                    ),
                                    TextButton(
                                      onPressed: () =>
                                          client.clearAuthentication(
                                            preservePendingLogout: true,
                                          ),
                                      child: Text(l10n.authChangeServer),
                                    ),
                                  ],
                                ),
                        ),
                      ),
                  ],
                ),
              );
            },

          );
        },
      ),
    );
  }
}

class AuthenticationGate extends StatefulWidget {
  const AuthenticationGate({super.key});
  @override
  State<AuthenticationGate> createState() => _AuthenticationGateState();
}

class _AuthenticationGateState extends State<AuthenticationGate>
    with WidgetsBindingObserver {
  bool _loading = true;
  bool _unavailable = false;
  Future<void> _validate() async {
    setState(() {
      _loading = true;
      _unavailable = false;
    });
    try {
      await context.read<ApiClient>().loadSession();
    } catch (error) {
      if (mounted && !(error is ApiException && error.statusCode == 401)) {
        _unavailable = true;
      }
    }
    if (mounted) setState(() => _loading = false);
  }

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    final api = context.read<ApiClient>();
    if (api.sessionChecked) {
      _loading = false;
    } else {
      Future.microtask(_validate);
    }
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed && !_loading) _validate();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final api = context.watch<ApiClient>();
    if (_loading) {
      return const Scaffold(body: Center(child: CircularProgressIndicator()));
    }
    if (_unavailable) {
      final l10n = AppLocalizations.of(context)!;
      return Scaffold(
        body: Center(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Text(l10n.authConnectionRequired),
              FilledButton(onPressed: _validate, child: Text(l10n.authRetry)),
              TextButton(
                onPressed: () =>
                    api.clearAuthentication(preservePendingLogout: true),
                child: Text(l10n.authChangeServer),
              ),
            ],
          ),
        ),
      );
    }
    return api.currentUser == null ? const LoginScreen() : const HomeShell();
  }
}

/// No timer, polling or lifecycle event renews authentication. Only foreground
/// pointer/keyboard interaction can ask the API for a rate-limited renewal.
class SessionActivity extends StatelessWidget {
  final Widget child;
  const SessionActivity({super.key, required this.child});
  void _activity(BuildContext context) {
    if (WidgetsBinding.instance.lifecycleState == AppLifecycleState.resumed) {
      context.read<ApiClient>().recordActivity();
    }
  }

  @override
  Widget build(BuildContext context) => Focus(
    canRequestFocus: false,
    onKeyEvent: (_, event) {
      if (event is KeyDownEvent) _activity(context);
      return KeyEventResult.ignored;
    },
    child: Listener(
      onPointerDown: (_) => _activity(context),
      onPointerSignal: (_) => _activity(context),
      child: child,
    ),
  );
}

enum _AppTab { stock, shopping, scan, activity, settings }

class _Tab {
  final _AppTab id;
  final Widget screen;
  final IconData icon;
  final String label;

  const _Tab({
    required this.id,
    required this.screen,
    required this.icon,
    required this.label,
  });
}

List<_Tab> _allTabs(BuildContext context) {
  final l10n = AppLocalizations.of(context)!;
  return [
    _Tab(
      id: _AppTab.stock,
      screen: const StockOverviewScreen(),
      icon: Icons.kitchen,
      label: l10n.stockTitle,
    ),
    _Tab(
      id: _AppTab.shopping,
      screen: const ShoppingListScreen(),
      icon: Icons.shopping_cart_outlined,
      label: l10n.shoppingListTitle,
    ),
    _Tab(
      id: _AppTab.scan,
      screen: const ScanScreen(),
      icon: Icons.qr_code_scanner,
      label: l10n.scanTitle,
    ),
    _Tab(
      id: _AppTab.activity,
      screen: const HouseholdActivityScreen(),
      icon: Icons.history,
      label: l10n.familyActivity,
    ),
    _Tab(
      id: _AppTab.settings,
      screen: const SettingsScreen(),
      icon: Icons.settings,
      label: l10n.settingsTitle,
    ),
  ];
}

/// Main content is centered and capped at this width on wide screens so text
/// and lists don't stretch uncomfortably far (#135). The bottom [NavigationBar]
/// is kept at every width for consistent navigation.
const double _contentMaxWidth = 900;

class HomeShell extends StatefulWidget {
  const HomeShell({super.key});

  @override
  State<HomeShell> createState() => _HomeShellState();
}

class _HomeShellState extends State<HomeShell> {
  _AppTab _selected = _AppTab.stock;

  @override
  Widget build(BuildContext context) {
    final pendingScans = context.watch<ScanQueue>().length;
    final scanEnabled = context.watch<SettingsProvider>().scanEnabled;

    final allTabs = _allTabs(context);
    final navigation=context.watch<AppNavigation?>();
    final routeTab=navigation?.tab;
    if(routeTab!=null)_selected=_AppTab.values.where((t)=>t.name==routeTab).firstOrNull??_AppTab.stock;
    final tabs = scanEnabled
        ? allTabs
        : allTabs.where((t) => t.id != _AppTab.scan).toList();
    var index = tabs.indexWhere((t) => t.id == _selected);
    if (index == -1) index = 0; // the selected tab (Scan) just disappeared

    Widget iconFor(_Tab t) => t.id == _AppTab.scan && pendingScans > 0
        ? Badge(label: Text('$pendingScans'), child: Icon(t.icon))
        : Icon(t.icon);

    final content = Center(
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: _contentMaxWidth),
        child: tabs[index].screen,
      ),
    );

    return Scaffold(
      body: content,
      bottomNavigationBar: NavigationBar(
        selectedIndex: index,
        onDestinationSelected: (i) {if(navigation!=null){navigation.selectTab(tabs[i].id.name);}else{setState(() => _selected = tabs[i].id);}},
        destinations: [
          for (final t in tabs)
            NavigationDestination(icon: iconFor(t), label: t.label),
        ],
      ),
    );
  }
}

class NavigationApplication extends StatefulWidget {
  final ThemeData? theme,darkTheme;final ThemeMode? themeMode;final Locale? locale;
  final Iterable<Locale> supportedLocales;final Iterable<LocalizationsDelegate<dynamic>>? localizationsDelegates;
  final String title;final bool debugShowCheckedModeBanner;final TransitionBuilder? builder;
  const NavigationApplication({super.key,this.theme,this.darkTheme,this.themeMode,this.locale,required this.supportedLocales,this.localizationsDelegates,this.title='',this.debugShowCheckedModeBanner=false,this.builder});
  @override State<NavigationApplication> createState()=>_NavigationApplicationState();
}
class _NavigationApplicationState extends State<NavigationApplication>{
  final router=AppNavigation();
  final information=PlatformRouteInformationProvider(initialRouteInformation:RouteInformation(uri:AppNavigation.initialLocation()));
  @override void dispose(){router.dispose();information.dispose();super.dispose();}
  @override Widget build(BuildContext context)=>ChangeNotifierProvider.value(value:router,child:MaterialApp.router(
    routeInformationProvider:information,routerDelegate:router,routeInformationParser:const AppRouteParser(),theme:widget.theme,darkTheme:widget.darkTheme,
    themeMode:widget.themeMode,locale:widget.locale,supportedLocales:widget.supportedLocales,localizationsDelegates:widget.localizationsDelegates,
    title:widget.title,debugShowCheckedModeBanner:widget.debugShowCheckedModeBanner,builder:widget.builder));
}
