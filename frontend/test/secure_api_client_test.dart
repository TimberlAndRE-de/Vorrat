import 'dart:async';
import 'dart:convert';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:vorrat/api/client.dart';
import 'package:vorrat/api/session_client.dart';
import 'package:vorrat/models/models.dart';
import 'package:vorrat/state/settings_provider.dart';
import 'package:vorrat/state/stock_provider.dart';

const loginBody = '{"user":{"id":1,"is_admin":true},"csrf_token":"csrf"}';

void main() {
  setUp(() => SharedPreferences.setMockInitialValues({}));

  for (final status in [200, 401]) {
    test(
      'late $status inventory response cannot overwrite the next identity',
      () async {
        final settings = SettingsProvider();
        await settings.setServerUrl('https://first.example');
        final pending = Completer<http.Response>();
        final started = Completer<void>();
        final api = ApiClient(
          settings,
          client: MockClient((request) async {
            if (request.url.path == '/api/auth/login') {
              return http.Response(loginBody, 200);
            }
            started.complete();
            return pending.future;
          }),
        );
        await api.login('first', 'long-password-first');
        final oldRead = api.listLocations();
        await started.future;
        final rejected = expectLater(
          oldRead,
          throwsA(isA<StaleSessionResponse>()),
        );
        await settings.setServerUrl('https://second.example');
        await api.login('second', 'long-password-second');
        pending.complete(
          http.Response(
            status == 200 ? '[{"id":1,"name":"old private data"}]' : '{}',
            status,
          ),
        );
        await rejected;
        expect(api.currentUser, isNotNull);
        api.dispose();
      },
    );
  }

  test(
    'logout clears identity immediately and serializes subsequent login',
    () async {
      final settings = SettingsProvider();
      await settings.setServerUrl('https://inventory.example');
      final pending = Completer<http.Response>();
      final started = Completer<void>();
      http.Request? logoutRequest;
      final api = ApiClient(
        settings,
        client: MockClient((request) async {
          if (request.url.path == '/api/auth/login') {
            return http.Response(
              loginBody,
              200,
              headers: {'set-cookie': '__Host-vorrat_session=opaque; HttpOnly'},
            );
          }
          logoutRequest = request;
          started.complete();
          return pending.future;
        }),
      );
      await api.login('admin', 'long-password-test');
      final logout = api.logout();
      expect(api.currentUser, isNull);
      await started.future;
      await expectLater(
        api.login('other', 'long-password-other'),
        throwsStateError,
      );
      expect(logoutRequest!.headers['Cookie'], '__Host-vorrat_session=opaque');
      expect(logoutRequest!.headers['X-CSRF-Token'], 'csrf');
      pending.complete(http.Response('', 204));
      await logout;
      await api.login('other', 'long-password-other');
      expect(api.currentUser, isNotNull);
      api.dispose();
    },
  );

  test(
    'response bodies are rejected if identity changes after headers',
    () async {
      final body = StreamController<List<int>>();
      final client = SessionClient(
        MockClient.streaming(
          (request, _) async => http.StreamedResponse(body.stream, 200),
        ),
      )..credentialOrigin = 'https://inventory.example';
      final pending = client.get(
        Uri.parse('https://inventory.example/api/products'),
      );
      await Future<void>.delayed(Duration.zero);
      final rejected = expectLater(
        pending,
        throwsA(isA<StaleSessionResponse>()),
      );
      client.clear();
      body.add(utf8.encode('private data'));
      await body.close();
      await rejected;
      client.close();
    },
  );

  test(
    'all redirects including public-client redirects are disabled',
    () async {
      http.Request? sent;
      final client = SessionClient(
        MockClient((request) async {
          sent = request;
          return http.Response(
            '',
            302,
            headers: {'location': 'https://evil.example'},
          );
        }),
      )..credentialOrigin = 'https://inventory.example';
      final response = await client.get(
        Uri.parse('https://external.example/photo.png'),
      );
      expect(response.statusCode, 302);
      expect(sent!.followRedirects, isFalse);
      expect(sent!.headers['Cookie'], isNull);
      expect(sent!.headers['X-CSRF-Token'], isNull);
      client.close();
    },
  );

  test(
    'same-origin image URLs cannot target API, identity or backup routes',
    () async {
      final settings = SettingsProvider();
      await settings.setServerUrl('https://inventory.example');
      final api = ApiClient(
        settings,
        client: MockClient((_) async => throw StateError('must not fetch')),
      );
      for (final url in [
        '/api/backup',
        '/api/auth/session',
        '/uploads/../auth.db',
        '//evil.example/image.png',
        'https://user:secret@inventory.example/uploads/photo.png',
      ]) {
        await expectLater(api.loadImage(url), throwsArgumentError);
      }
      expect(
        api.resolveImageUrl('https://external.example/photo.png'),
        'https://external.example/photo.png',
      );
      api.dispose();
    },
  );

  test(
    'token management uses browser session CSRF and never a bearer header',
    () async {
      final settings = SettingsProvider();
      await settings.setServerUrl('https://inventory.example');
      final requests = <http.Request>[];
      final api = ApiClient(
        settings,
        client: MockClient((request) async {
          requests.add(request);
          if (request.url.path == '/api/auth/login') {
            return http.Response(loginBody, 200);
          }
          if (request.method == 'POST') {
            return http.Response('{"id":1,"secret":"vrt_once"}', 201);
          }
          if (request.method == 'DELETE') return http.Response('', 204);
          return http.Response('[]', 200);
        }),
      );
      await api.login('admin', 'long-password-test');
      final created = await api.createIntegrationToken('n8n', [
        'expiry:read',
      ], DateTime.now().add(const Duration(days: 1)));
      expect(created['secret'], 'vrt_once');
      await api.integrationTokens();
      await api.revokeIntegrationToken(1);
      for (final request in requests.skip(1)) {
        expect(request.headers['Authorization'], isNull);
        if (request.method != 'GET') {
          expect(request.headers['X-CSRF-Token'], 'csrf');
        }
      }
      api.dispose();
    },
  );

  test('disposed stock providers discard delayed private state', () async {
    final settings = SettingsProvider();
    final api = DelayedInventoryApi(settings);
    final provider = StockProvider(api);
    final refresh = provider.refresh();
    final preferences = provider.loadSettings();
    provider.dispose();
    api.inventory.complete([]);
    api.preferences.complete(
      AppSettingsData(expiringSoonDays: 99, currency: 'USD'),
    );
    await refresh;
    await preferences;
    expect(provider.items, isEmpty);
    expect(provider.expiringSoonDays, 3);
    api.dispose();
  });
}

class DelayedInventoryApi extends ApiClient {
  DelayedInventoryApi(super.settings);
  final inventory = Completer<List<StockItem>>();
  final preferences = Completer<AppSettingsData>();
  @override
  Future<List<StockItem>> listStock({
    int? locationId,
    int? productId,
    String? search,
    int? expiringWithinDays,
    int? categoryId,
    int? limit,
    int? offset,
  }) => inventory.future;
  @override
  Future<AppSettingsData> getSettings() => preferences.future;
}
