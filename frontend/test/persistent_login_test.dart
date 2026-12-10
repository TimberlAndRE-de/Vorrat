import 'dart:async';
import 'dart:convert';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:vorrat/api/client.dart';
import 'package:vorrat/api/session_client.dart';
import 'package:vorrat/api/session_store.dart';
import 'package:vorrat/api/session_store_browser.dart';
import 'package:vorrat/api/session_store_native.dart';
import 'package:vorrat/l10n/app_localizations.dart';
import 'package:vorrat/main.dart';
import 'package:vorrat/state/settings_provider.dart';
import 'package:vorrat/state/scan_history.dart';

const origin = 'https://inventory.example';
final cookie = '__Host-vorrat_session=${List.filled(43, 'A').join()}';
const sessionBody =
    '{"user":{"id":1,"username":"admin","is_admin":true},"csrf_token":"csrf"}';

Future<SettingsProvider> configured() async {
  final settings = SettingsProvider();
  await settings.setServerUrl(origin);
  return settings;
}

void main() {
  test('verified same-account resume preserves draft epoch; account and role changes invalidate',() async {
    SharedPreferences.setMockInitialValues({});final settings=await configured();
    var user={'id':1,'account_id':'immutable-account','username':'admin','is_admin':true};
    final api=ApiClient(settings,client:MockClient((request)async=>http.Response(jsonEncode({'user':user,'csrf_token':'csrf'}),200)));
    await api.loadSession();final epoch=api.identityVersion;
    await api.loadSession();expect(api.identityVersion,epoch);expect(api.sessionChecked,isTrue);
    user={...user,'is_admin':false};await api.loadSession();expect(api.identityVersion,greaterThan(epoch));
    final roleEpoch=api.identityVersion;
    user={...user,'account_id':'replacement-account'};await api.loadSession();expect(api.identityVersion,greaterThan(roleEpoch));
    api.dispose();
  });

  setUp(() => SharedPreferences.setMockInitialValues({}));

  for (final changedIdentity in [false, true]) {
    test('OCR waits for resume verification and rejects changed identity=$changedIdentity', () async {
      final settings = await configured();
      final pending = Completer<http.Response>();
      final requested = Completer<void>();
      var sessions = 0;
      var uploads = 0;
      Map<String, dynamic> session(String account) => {
        'user': {'id': 1, 'account_id': account, 'username': 'admin', 'is_admin': true},
        'csrf_token': 'csrf',
      };
      final api = ApiClient(settings, client: MockClient((request) async {
        if (request.url.path == '/api/auth/session') {
          sessions++;
          if (sessions == 1) return http.Response(jsonEncode(session('original')), 200);
          requested.complete();
          return pending.future;
        }
        expect(request.url.path, '/api/ocr/expiry-label');
        expect(request.headers['X-Vorrat-Account'], 'original');
        uploads++;
        return http.Response('{"candidates":[]}', 200);
      }));
      await api.loadSession();
      final epoch = api.identityVersion;
      final verifying = api.loadSession();
      await requested.future;
      final ocr = api.ocrDraft([137,80,78,71,13,10,26,10], 'capture.png', 'draft');
      final result = changedIdentity
          ? expectLater(ocr, throwsA(isA<StaleSessionResponse>()))
          : expectLater(ocr, completion(containsPair('candidates', isEmpty)));
      await Future<void>.delayed(Duration.zero);
      expect(uploads, 0);
      expect(api.sessionChecked, isFalse);
      pending.complete(http.Response(jsonEncode(session(changedIdentity ? 'replacement' : 'original')), 200));
      await verifying;
      await result;
      expect(uploads, changedIdentity ? 0 : 1);
      expect(api.identityVersion, changedIdentity ? greaterThan(epoch) : epoch);
      api.dispose();
    });
  }



  test(
    'native secure adapter retains origin-bound credential with device-only Keychain options',
    () async {
      FlutterSecureStorage.setMockInitialValues({});
      final store = NativeSessionStore();
      expect(
        store.storage.iOptions.accessibility,
        KeychainAccessibility.first_unlock_this_device,
      );
      expect(store.storage.iOptions.synchronizable, false);
      final record = jsonEncode({
        'origin': origin,
        'cookie': cookie,
        'logout': false,
      });
      await store.write(origin, record);
      expect(await NativeSessionStore().read(origin), record);
      await store.write(origin, null);
      expect(await store.read(origin), isNull);
    },
  );

  test(
    'native restart restores secure cookie but never persists password or CSRF',
    () async {
      final store =
          MemorySessionStore(); // Fake platform keystore for transport tests.
      final requests = <http.Request>[];
      http.Client network() => MockClient((request) async {
        requests.add(request);
        return http.Response(
          sessionBody,
          200,
          headers: request.url.path.endsWith('/login')
              ? {'set-cookie': '$cookie; Secure; HttpOnly'}
              : {},
        );
      });
      final settings = await configured();
      final first = ApiClient(settings, client: network(), sessionStore: store);
      await first.login('admin', 'never-persist-this-password');
      expect(store.value, contains(cookie));
      expect(store.value, isNot(contains('never-persist-this-password')));
      expect(store.value, isNot(contains('csrf')));
      first.dispose();
      final restarted = ApiClient(
        settings,
        client: network(),
        sessionStore: store,
      );
      expect(restarted.currentUser, isNull);
      await restarted.loadSession();
      expect(requests.last.headers['Cookie'], cookie);
      expect(restarted.currentUser!['id'], 1);
      restarted.dispose();
    },
  );

  test(
    'browser/PWA restart validates HttpOnly-cookie session and stores only logout intent',
    () async {
      final store = BrowserSessionStore();
      await store.write(
        origin,
        jsonEncode({
          'origin': origin,
          'cookie': 'secret',
          'csrf': 'secret',
          'logout': true,
        }),
      );
      expect(await store.read(origin), isNot(contains('secret')));
      await store.write(origin, null);
      for (var restart = 0; restart < 2; restart++) {
        final transport = SessionClient(
          MockClient((request) async {
            expect(request.headers['Cookie'], isNull);
            return http.Response(sessionBody, 200);
          }),
          browser: true,
          store: store,
        )..credentialOrigin = origin;
        await transport.restore(origin);
        expect(
          (await transport.get(
            Uri.parse('$origin/api/auth/session'),
          )).statusCode,
          200,
        );
        expect(await store.read(origin), isNull);
        transport.close();
      }
    },
  );

  test(
    'insecure or different origins cannot restore a stored native credential',
    () async {
      for (final other in [
        'http://inventory.example',
        'https://other.example',
        'https://inventory.example:8443',
      ]) {
        final store = MemorySessionStore()
          ..value = jsonEncode({'origin': origin, 'cookie': cookie});
        final transport = SessionClient(
          MockClient((request) async {
            expect(request.headers['Cookie'], isNull);
            expect(request.headers['X-CSRF-Token'], isNull);
            return http.Response('{}', 200);
          }),
          store: store,
        )..credentialOrigin = other;
        await transport.restore(other);
        await transport.get(Uri.parse('$other/api/auth/session'));
        transport.close();
      }
    },
  );

  test(
    'temporary network failure retains credential and later validation restores identity',
    () async {
      final store = MemorySessionStore()
        ..value = jsonEncode({'origin': origin, 'cookie': cookie});
      var offline = true;
      final api = ApiClient(
        await configured(),
        sessionStore: store,
        client: MockClient((request) async {
          if (offline) throw http.ClientException('offline');
          return http.Response(sessionBody, 200);
        }),
      );
      await expectLater(
        api.loadSession(),
        throwsA(isA<http.ClientException>()),
      );
      expect(api.currentUser, isNull);
      expect(api.sessionChecked, false);
      expect(store.value, contains(cookie));
      offline = false;
      await api.loadSession();
      expect(api.currentUser!['id'], 1);
      api.dispose();
    },
  );

  test(
    'expired or revoked stored session is forgotten and never treated as authenticated',
    () async {
      final store = MemorySessionStore()
        ..value = jsonEncode({'origin': origin, 'cookie': cookie});
      final api = ApiClient(
        await configured(),
        sessionStore: store,
        client: MockClient(
          (_) async =>
              http.Response('{"detail":"authentication_required"}', 401),
        ),
      );
      await expectLater(api.loadSession(), throwsA(isA<ApiException>()));
      await Future<void>.delayed(Duration.zero);
      expect(api.currentUser, isNull);
      expect(api.sessionChecked, true);
      expect(store.value, isNull);
      api.dispose();
    },
  );

  test(
    'offline logout hides identity and durable intent revokes on next connected restart',
    () async {
      final store = MemorySessionStore();
      var offline = false;
      var revocations = 0;
      http.Client network() => MockClient((request) async {
        if (offline) throw http.ClientException('offline');
        if (request.url.path == '/api/auth/logout') {
          revocations++;
          expect(request.headers['Cookie'], cookie);
          expect(request.headers['X-CSRF-Token'], 'csrf');
          return http.Response(
            '',
            204,
            headers: {'set-cookie': '__Host-vorrat_session=; Max-Age=0'},
          );
        }
        return http.Response(
          sessionBody,
          200,
          headers: request.url.path.endsWith('/login')
              ? {'set-cookie': '$cookie; HttpOnly; Secure'}
              : {},
        );
      });
      final settings = await configured();
      final api = ApiClient(settings, sessionStore: store, client: network());
      await api.login('admin', 'long-password');
      offline = true;
      await expectLater(api.logout(), throwsA(isA<http.ClientException>()));
      expect(api.currentUser, isNull);
      expect(jsonDecode(store.value!)['logout'], true);
      api.dispose();
      offline = false;
      final restarted = ApiClient(
        settings,
        sessionStore: store,
        client: network(),
      );
      await restarted.loadSession();
      expect(restarted.currentUser, isNull);
      expect(revocations, 1);
      await Future<void>.delayed(Duration.zero);
      expect(store.value, isNull);
      restarted.dispose();
    },
  );

  test(
    'health and session probes never renew; foreground activity is coalesced',
    () async {
      final paths = <String>[];
      final api = ApiClient(
        await configured(),
        sessionStore: MemorySessionStore(),
        client: MockClient((request) async {
          paths.add(request.url.path);
          return request.url.path == '/api/auth/activity'
              ? http.Response('', 204)
              : http.Response(sessionBody, 200);
        }),
      );
      await api.loadSession();
      await api.checkHealth();
      expect(paths, isNot(contains('/api/auth/activity')));
      await Future.wait([
        api.recordActivity(),
        api.recordActivity(),
        api.recordActivity(),
      ]);
      await api.recordActivity();
      expect(paths.where((path) => path == '/api/auth/activity').length, 1);
      api.dispose();
    },
  );

  test(
    'pending logout-all revokes all devices before any restored identity is exposed',
    () async {
      final store = MemorySessionStore()
        ..value = jsonEncode({
          'origin': origin,
          'cookie': cookie,
          'logout': true,
          'all': true,
        });
      final paths = <String>[];
      final api = ApiClient(
        await configured(),
        sessionStore: store,
        client: MockClient((request) async {
          paths.add(request.url.path);
          return request.method == 'GET'
              ? http.Response(sessionBody, 200)
              : http.Response('', 204);
        }),
      );
      await api.loadSession();
      expect(paths, ['/api/auth/session', '/api/auth/logout-all']);
      expect(api.currentUser, isNull);
      api.dispose();
    },
  );

  test(
    'browser logout intent survives use of another origin without persisting credentials',
    () async {
      final store = BrowserSessionStore();
      await store.write(
        origin,
        jsonEncode({
          'origin': origin,
          'cookie': 'secret',
          'logout': true,
          'all': true,
        }),
      );
      final client = SessionClient(
        MockClient((_) async => http.Response('{}', 200)),
        browser: true,
        store: store,
      )..credentialOrigin = origin;
      // Exercise a server change before pending intent has even been read.
      client.clear(preservePendingLogout: true);
      client.credentialOrigin = 'https://other.example';
      await client.restore('https://other.example');
      await client.remember();
      client.clear();
      client.credentialOrigin = origin;
      await client.restore(origin);
      expect(client.pendingLogout, true);
      expect(client.pendingLogoutAll, true);
      expect(await store.read(origin), isNot(contains('secret')));
      client.close();
    },
  );

  test(
    'native offline logout survives server switching and revokes before returning to the old account',
    () async {
      FlutterSecureStorage.setMockInitialValues({});
      final store = NativeSessionStore();
      final settings = await configured();
      var offline = false;
      var oldRevocations = 0;
      final api = ApiClient(
        settings,
        sessionStore: store,
        client: MockClient((request) async {
          if (offline) throw http.ClientException('offline');
          if (request.url.path == '/api/auth/logout') {
            if (request.url.origin == origin) oldRevocations++;
            return http.Response('', 204);
          }
          final body = request.url.origin == origin
              ? sessionBody
              : '{"user":{"id":2},"csrf_token":"new"}';
          return http.Response(
            body,
            200,
            headers: request.url.path.endsWith('/login')
                ? {'set-cookie': '$cookie; HttpOnly; Secure'}
                : {},
          );
        }),
      );
      await api.login('admin', 'password');
      offline = true;
      await expectLater(api.logout(), throwsA(isA<http.ClientException>()));
      await settings.setServerUrl('https://other.example');
      offline = false;
      await api.login('other', 'password');
      expect(api.currentUser!['id'], 2);
      await settings.setServerUrl(origin);
      await api.loadSession();
      expect(api.currentUser, isNull);
      expect(oldRevocations, 1);
      api.dispose();
    },
  );

  test(
    'a delayed secure write cannot restore credentials after logout or server invalidation',
    () async {
      final store = GatedWriteStore();
      final transport = SessionClient(
        MockClient(
          (_) async => http.Response(
            '{}',
            200,
            headers: {'set-cookie': '$cookie; HttpOnly; Secure'},
          ),
        ),
        store: store,
      )..credentialOrigin = origin;
      final response = transport.post(Uri.parse('$origin/api/auth/login'));
      await store.started.future;
      final rejected = expectLater(
        response,
        throwsA(isA<StaleSessionResponse>()),
      );
      transport.clear();
      store.release.complete();
      await rejected;
      await transport.restore(origin);
      expect(transport.sessionHeaders['Cookie'], isNull);
      expect(store.value, isNull);
      transport.close();
    },
  );

  test(
    'server/account scan caches are isolated and can be restored only for the same identity',
    () async {
      final history = ScanHistory();
      await history.selectIdentity('$origin:1');
      await history.add('123', 'Private name');
      await history.selectIdentity('$origin:2');
      expect(history.entries, isEmpty);
      await history.selectIdentity('https://other.example:1');
      expect(history.entries, isEmpty);
      await history.selectIdentity(null);
      expect(history.entries, isEmpty);
      await history.selectIdentity('$origin:1');
      expect(history.entries.single.name, 'Private name');
    },
  );

  testWidgets(
    'network failure shows localized verification retry, never private content or forced login',
    (tester) async {
      final settings = await configured();
      final store = MemorySessionStore()
        ..value = jsonEncode({'origin': origin, 'cookie': cookie});
      final api = ApiClient(
        settings,
        sessionStore: store,
        client: MockClient((_) async => throw http.ClientException('offline')),
      );
      await tester.pumpWidget(
        ChangeNotifierProvider.value(
          value: api,
          child: MaterialApp(
            localizationsDelegates: AppLocalizations.localizationsDelegates,
            supportedLocales: AppLocalizations.supportedLocales,
            home: const AuthenticationGate(),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('Retry'), findsOneWidget);
      expect(find.byType(TextField), findsNothing);
      expect(store.value, contains(cookie));
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets(
    'automatic rebuilds do not send activity; explicit pointer and keyboard events do',
    (tester) async {
      final settings = await configured();
      final api = CountingActivityApi(settings);
      await tester.pumpWidget(
        ChangeNotifierProvider<ApiClient>.value(
          value: api,
          child: const MaterialApp(
            home: SessionActivity(child: Scaffold(body: TextField())),
          ),
        ),
      );
      await tester.pump();
      expect(api.activities, 0);
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
      await tester.tap(find.byType(TextField));
      await tester.sendKeyEvent(LogicalKeyboardKey.keyA);
      expect(api.activities, greaterThan(0));
      final beforeBackground = api.activities;
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
      await tester.sendKeyEvent(LogicalKeyboardKey.keyB);
      expect(api.activities, beforeBackground);
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    },
  );
}

class CountingActivityApi extends ApiClient {
  int activities = 0;
  CountingActivityApi(super.settings);
  @override
  Future<void> recordActivity() async {
    activities++;
  }
}

class GatedWriteStore extends MemorySessionStore {
  final started = Completer<void>();
  final release = Completer<void>();
  bool first = true;
  @override
  Future<void> write(String origin, String? value) async {
    if (first) {
      first = false;
      started.complete();
      await release.future;
    }
    await super.write(origin, value);
  }
}
