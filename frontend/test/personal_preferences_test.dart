import 'dart:async';
import 'dart:convert';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:vorrat/api/client.dart';
import 'package:vorrat/api/session_client.dart';
import 'package:vorrat/state/settings_provider.dart';

void main() {
  for (final transition in ['clear', 'server', 'login', 'logout']) {
    test('delayed accepted PATCH is bound to original account during $transition', () async {
      final configured = SettingsProvider();
      await configured.setServerUrl('https://household.example');
      final pending = Completer<http.Response>(), sent = Completer<void>();
      final api = ApiClient(configured, client: MockClient((request) async {
        if (request.method == 'PATCH') {
          expect(request.headers['X-Vorrat-Account'], 'original');
          sent.complete();
          return pending.future;
        }
        if (request.url.path.endsWith('/login')) {
          return http.Response(jsonEncode({'user': {'id': 2, 'account_id': 'next'}, 'csrf_token': 'next-csrf'}), 200);
        }
        return http.Response('', 204);
      }));
      api.currentUser = {'id': 1, 'account_id': 'original'};
      api.sessionChecked = true;
      final write = api.savePersonalPreferences({'language': 'de'});
      final rejected = expectLater(write, throwsA(isA<StaleSessionResponse>()));
      await sent.future;
      if (transition == 'server') {
        await configured.setServerUrl('https://other.example');
      } else if (transition == 'login') {
        await api.login('next', 'a sufficiently long password');
      } else if (transition == 'logout') {
        await api.logout();
      } else {
        api.clearAuthentication();
      }
      // The old server may already have committed for the original account.
      // Its acknowledgement must never become a save success for this UI.
      pending.complete(http.Response(jsonEncode({...ApiClient.defaultPreferences, 'language': 'de'}), 200));
      await rejected;
      expect(api.personalPreferences, ApiClient.defaultPreferences);
      expect(api.preferencesLoaded, isFalse);
      api.dispose();
    });
  }
  setUp(() => SharedPreferences.setMockInitialValues({}));
  Future<SettingsProvider> settings() async {
    final result = SettingsProvider();
    await result.setServerUrl('https://household.example');
    return result;
  }

  test(
    'personal preference writes are serialized and never assign legacy device settings',
    () async {
      final stored = {...ApiClient.defaultPreferences};
      final requests = <http.Request>[];
      final api = ApiClient(
        await settings(),
        client: MockClient((request) async {
          requests.add(request);
          if (request.method == 'PATCH') {
            stored.addAll(
              Map<String, String>.from(jsonDecode(request.body) as Map),
            );
          }
          return http.Response(jsonEncode(stored), 200);
        }),
      );
      api.currentUser = {'id': 1, 'account_id': 'one'};
      api.sessionChecked = true;
      await Future.wait([
        api.savePersonalPreferences({'sort': 'name'}),
        api.savePersonalPreferences({'view': 'grouped'}),
      ]);
      expect(api.personalPreferences['sort'], 'name');
      expect(api.personalPreferences['view'], 'grouped');
      expect(requests.map((r) => r.url.path).toSet(), {
        '/api/auth/preferences',
      });
      expect((await SharedPreferences.getInstance()).getKeys(), {'server_url'});
      api.dispose();
    },
  );
  test(
    'stale private preference reads cannot repopulate identity after server change',
    () async {
      final configured = await settings(), pending = Completer<http.Response>();
      final api = ApiClient(
        configured,
        client: MockClient((_) => pending.future),
      );
      api.currentUser = {'id': 1, 'account_id': 'old'};
      api.sessionChecked = true;
      final read = api.loadPersonalPreferences();
      await configured.setServerUrl('https://other.example');
      pending.complete(
        http.Response(
          jsonEncode({...ApiClient.defaultPreferences, 'language': 'de'}),
          200,
        ),
      );
      await read;
      expect(api.currentUser, isNull);
      expect(api.personalPreferences, ApiClient.defaultPreferences);
      api.dispose();
    },
  );
  test(
    'queued writes for an old identity are discarded rather than sent as a new user',
    () async {
      final pending = Completer<http.Response>(), started = Completer<void>();
      var requests = 0;
      final api = ApiClient(
        await settings(),
        client: MockClient((_) {
          requests++;
          started.complete();
          return pending.future;
        }),
      );
      api.currentUser = {'id': 1, 'account_id': 'old'};
      api.sessionChecked = true;
      final first = api.savePersonalPreferences({'sort': 'name'});
      final second = api.savePersonalPreferences({'view': 'grouped'});
      final rejected = expectLater(
        Future.wait([first, second]),
        throwsA(isA<StaleSessionResponse>()),
      );
      await started.future;
      api.clearAuthentication();
      api.currentUser = {'id': 2, 'account_id': 'new'};
      pending.complete(
        http.Response(jsonEncode(ApiClient.defaultPreferences), 200),
      );
      await rejected;
      expect(requests, 1);
      expect(api.personalPreferences, ApiClient.defaultPreferences);
      api.dispose();
    },
  );
}
