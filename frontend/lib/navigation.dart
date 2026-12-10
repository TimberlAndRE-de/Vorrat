import 'dart:async';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import 'api/client.dart';
import 'api/session_client.dart';
import 'main.dart' show AuthenticationGate;
import 'screens/product_batches_screen.dart';
import 'screens/product_detail_screen.dart';
import 'screens/product_edit_screen.dart';
import 'screens/batch_photos_screen.dart';
import 'screens/batch_editor_screen.dart';
import 'screens/settings_screen.dart';
import 'screens/products_screen.dart';
import 'screens/categories_screen.dart';
import 'screens/locations_screen.dart';
import 'screens/account_screen.dart';
import 'screens/integration_tokens_screen.dart';
import 'screens/consumption_history_screen.dart';
import 'screens/pending_scans_screen.dart';
import 'screens/scan_history_screen.dart';

String? screenPath(Widget screen) => switch (screen) {
  ProductBatchesScreen s => '/products/${s.productId}',
  ProductEditScreen s => '/products/${s.product.id}/edit',
  BatchEditorScreen s => '/batches/${s.entry.id}/${s.entry.batchUuid}',
  BatchPhotosScreen s => '/batches/${s.stockId}/${s.batchUuid}/photos',
  ProductDetailScreen _ => '/stock/new',
  ProductsScreen _ => '/settings/products',
  CategoriesScreen _ => '/settings/categories',
  LocationsScreen _ => '/settings/locations',
  AccountScreen _ => '/settings/account',
  IntegrationTokensScreen _ => '/settings/tokens',
  SettingsScreen _ => '/settings',
  ConsumptionHistoryScreen _ => '/stock/history',
  PendingScansScreen _ => '/scan/pending',
  ScanHistoryScreen _ => '/scan/history',
  _ => null,
};
Future<T?> pushAppScreen<T>(BuildContext context, Widget screen) {
  final nav = context.read<AppNavigation?>();
  final path = screenPath(screen);
  if (nav == null || path == null) {
    return Navigator.of(
      context,
    ).push<T>(MaterialPageRoute(builder: (_) => screen));
  }
  return nav.open<T>(path, screen: screen);
}

class AppRouteParser extends RouteInformationParser<Uri> {
  const AppRouteParser();
  @override
  Future<Uri> parseRouteInformation(RouteInformation routeInformation) async =>
      routeInformation.uri;
  @override
  RouteInformation restoreRouteInformation(Uri configuration) =>
      RouteInformation(uri: configuration);
}

class _RouteObserver extends NavigatorObserver {
  Route? top;
  @override
  void didPush(Route route, Route? previous) {
    top = route;
  }

  @override
  void didPop(Route route, Route? previous) {
    top = previous;
  }

  @override
  void didRemove(Route route, Route? previous) {
    if (top == route) top = previous;
  }
}

/// Small page-backed adapter around existing screens. No credentials or draft
/// input are serialized into route information. Authentication stays in the gate.
class AppNavigation extends RouterDelegate<Uri>
    with ChangeNotifier, PopNavigatorRouterDelegateMixin<Uri> {
  @override
  final GlobalKey<NavigatorState> navigatorKey = GlobalKey<NavigatorState>();
  final observer = _RouteObserver();
  final guards = <Object, Future<bool> Function()>{};
  final _paths = <String>[];
  static Uri initialLocation() {
    final fragment = Uri.base.fragment;
    return fragment.startsWith('/')
        ? Uri.parse(fragment)
        : Uri.parse(
            WidgetsBinding.instance.platformDispatcher.defaultRouteName,
          );
  }

  AppNavigation() {
    final initial = safePath(initialLocation());
    _paths.add(
      [
            '/stock',
            '/shopping',
            '/scan',
            '/activity',
            '/settings',
          ].contains(initial)
          ? initial
          : '/stock',
    );
    if (_paths.last != initial) _paths.add(initial);
  }
  final _screens = <String, Widget>{};
  final _results = <String, Completer<Object?>>{};
  String get path => _paths.last;
  String get tab =>
      _paths.first.split('/').where((s) => s.isNotEmpty).firstOrNull ?? 'stock';
  @override
  Uri get currentConfiguration => Uri(path: path);
  static String safePath(Uri uri) {
    final p = uri.path;
    if (p == '/' || p.isEmpty) return '/stock';
    if (RegExp(r'^/(stock|shopping|scan|activity|settings)$').hasMatch(p) ||
        RegExp(
          r'^/(?:stock/(?:new|history)|scan/(?:pending|history)|settings/(?:products|categories|locations|account|tokens)|products/[1-9][0-9]*(?:/edit)?|batches/[1-9][0-9]*/[a-f0-9-]{36}(?:/photos)?)$',
        ).hasMatch(p)) {
      return p;
    }
    return '/stock';
  }

  void selectTab(String value) {
    if (path == '/$value') return;
    _finishRemoved(0);
    _paths
      ..clear()
      ..add('/$value');
    notifyListeners();
  }

  Future<T?> open<T>(String value, {Widget? screen}) async {
    final next = safePath(Uri.parse(value));
    if (next == path) return null;
    if (screen != null) _screens[next] = screen;
    final done = Completer<Object?>();
    _results[next] = done;
    _paths.add(next);
    notifyListeners();
    return (await done.future) as T?;
  }

  void _finishRemoved(int from) {
    for (final p in _paths.skip(from)) {
      _screens.remove(p);
      final result = _results.remove(p);
      if (result != null && !result.isCompleted) result.complete();
    }
  }

  @override
  Future<void> setNewRoutePath(Uri config) async {
    final next = safePath(config);
    // Browser Back first dismisses a pageless modal, respecting its PopScope.
    if (observer.top != null &&
        observer.top!.settings is! Page &&
        navigatorKey.currentState?.canPop() == true) {
      await navigatorKey.currentState!.maybePop();
      notifyListeners();
      return;
    }
    for (final confirm in List.of(guards.values)) {
      if (!await confirm()) {
        notifyListeners();
        return;
      }
    }
    final index = _paths.indexOf(next);
    if (index >= 0) {
      _finishRemoved(index + 1);
      _paths.removeRange(index + 1, _paths.length);
    } else {
      _finishRemoved(0);
      _paths
        ..clear()
        ..add(
          next == '/shopping' ||
                  next == '/scan' ||
                  next == '/activity' ||
                  next == '/settings'
              ? next
              : '/stock',
        );
      if (_paths.last != next) _paths.add(next);
    }
    notifyListeners();
  }

  @override
  void dispose() {
    _finishRemoved(0);
    guards.clear();
    super.dispose();
  }

  @override
  Future<bool> popRoute() async =>
      navigatorKey.currentState?.maybePop() ?? false;
  @override
  Widget build(BuildContext context) {
    final api = context.watch<ApiClient>();
    final authenticated =
        api.currentUser !=
        null; // Unverified retained pages are offstage behind the global session lock.
    return Navigator(
      key: navigatorKey,
      observers: [observer],
      pages: [
        const MaterialPage(key: ValueKey('gate'), child: AuthenticationGate()),
        if (authenticated)
          for (final p in _paths.skip(1))
            MaterialPage<Object?>(
              key: ValueKey(p),
              name: p,
              onPopInvoked: (didPop, result) {
                if (didPop) {
                  final done = _results.remove(p);
                  if (done != null && !done.isCompleted) done.complete(result);
                }
              },
              child: _screens[p] ?? _DeepScreen(path: p),
            ),
      ],
      onDidRemovePage: (page) {
        final p = (page.key as ValueKey).value;
        if (_paths.contains(p)) {
          _screens.remove(p);
          _paths.remove(p);
          notifyListeners();
        }
      },
    );
  }
}

class _DeepScreen extends StatefulWidget {
  final String path;
  const _DeepScreen({required this.path});
  @override
  State<_DeepScreen> createState() => _DeepScreenState();
}

class _DeepScreenState extends State<_DeepScreen> {
  late final Future<Widget> screen;
  @override
  void initState() {
    super.initState();
    screen = _load();
  }

  Future<Widget> _load() async {
    final api = context.read<ApiClient>();
    final parts = widget.path.split('/');
    final epoch = api.identityVersion;
    Widget result;
    if (parts[1] == 'products') {
      final product = await api.getProduct(int.parse(parts[2]));
      result = parts.last == 'edit'
          ? ProductEditScreen(product: product)
          : ProductBatchesScreen(
              productId: product.id,
              productName: product.name,
            );
    } else if (parts[1] == 'batches') {
      final rows = await api.listStock();
      final row = rows
          .where((r) => r.id == int.parse(parts[2]) && r.batchUuid == parts[3])
          .firstOrNull;
      if (row == null) throw StateError('Batch unavailable');
      if (parts.last == 'photos') {
        result = BatchPhotosScreen(
          stockId: row.id,
          productId: row.productId,
          batchUuid: row.batchUuid,
          productUuid: row.productUuid,
        );
      } else {
        final product = await api.getProduct(row.productId);
        if (product.productUuid != row.productUuid) {
          throw StateError('Product lifetime changed');
        }
        result = BatchEditorScreen(product: product, entry: row);
      }
    } else {
      result = switch (widget.path) {
        '/stock/new' => const ProductDetailScreen(),
        '/stock/history' => const ConsumptionHistoryScreen(),
        '/scan/history' => const ScanHistoryScreen(),
        '/scan/pending' => const PendingScansScreen(),
        '/settings/products' => const ProductsScreen(),
        '/settings/categories' => const CategoriesScreen(),
        '/settings/locations' => const LocationsScreen(),
        '/settings/account' => const AccountScreen(),
        '/settings/tokens' => const IntegrationTokensScreen(),
        _ => const SettingsScreen(),
      };
    }
    if (api.identityVersion != epoch) throw StaleSessionResponse();
    return result;
  }

  @override
  Widget build(BuildContext context) => FutureBuilder<Widget>(
    future: screen,
    builder: (context, value) {
      if (value.hasData) return value.data!;
      return Scaffold(
        appBar: AppBar(),
        body: Center(
          child: value.hasError
              ? const Icon(Icons.error_outline)
              : const CircularProgressIndicator(),
        ),
      );
    },
  );
}
