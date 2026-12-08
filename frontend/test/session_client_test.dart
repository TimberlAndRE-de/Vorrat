import 'dart:convert';
import 'dart:async';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:vorrat/api/client.dart';
import 'package:vorrat/api/session_client.dart';
import 'package:vorrat/state/settings_provider.dart';

void main() {
  test(
    'native credentials are memory-only and bound to the exact origin',
    () async {
      final requests = <http.Request>[];
      final client = SessionClient(
        MockClient((request) async {
          requests.add(request);
          return http.Response(
            '{}',
            200,
            headers: request.url.path == '/login'
                ? {
                    'set-cookie':
                        '__Host-vorrat_session=opaque; Path=/; Secure; HttpOnly',
                  }
                : {},
          );
        }),
      )..credentialOrigin = 'https://inventory.example';
      await client.post(Uri.parse('https://inventory.example/login'));
      client.csrfToken = 'csrf';
      await client.post(Uri.parse('https://inventory.example/api/products'));
      expect(requests.last.headers['Cookie'], '__Host-vorrat_session=opaque');
      expect(requests.last.headers['X-CSRF-Token'], 'csrf');
      expect(requests.last.followRedirects, isFalse);
      await client.get(
        Uri.parse('https://inventory.example/uploads/photo.png'),
      );
      expect(requests.last.headers['Cookie'], isNotNull);
      expect(requests.last.headers['X-CSRF-Token'], isNull);
      for (final origin in [
        'https://other.example',
        'http://inventory.example',
        'https://inventory.example:8443',
      ]) {
        await client.post(Uri.parse('$origin/api/products'));
        expect(requests.last.headers['Cookie'], isNull);
        expect(requests.last.headers['X-CSRF-Token'], isNull);
      }
      client.clear();
      await client.post(Uri.parse('https://inventory.example/api/products'));
      expect(requests.last.headers['Cookie'], isNull);
      expect(requests.last.headers['X-CSRF-Token'], isNull);
      client.close();
    },
  );

  test(
    'browser transport never reads or manually attaches HttpOnly cookies',
    () async {
      http.Request? last;
      final client = SessionClient(
        MockClient((request) async {
          last = request;
          return http.Response(
            '{}',
            200,
            headers: {'set-cookie': 'vorrat_session=secret; HttpOnly'},
          );
        }),
        browser: true,
      )..credentialOrigin = 'https://inventory.example';
      await client.post(Uri.parse('https://inventory.example/login'));
      await client.get(Uri.parse('https://inventory.example/api/products'));
      expect(last!.headers['Cookie'], isNull);
      client.close();
    },
  );

  test(
    'API mutation, CSV, multipart, media and download share session transport',
    () async {
      SharedPreferences.setMockInitialValues({});
      final settings = SettingsProvider();
      await settings.setServerUrl('https://inventory.example');
      final requests = <http.Request>[];
      var expired = false;
      final api = ApiClient(
        settings,
        client: MockClient((request) async {
          requests.add(request);
          if (request.url.path == '/api/auth/login') {
            return http.Response(
              jsonEncode({
                'user': {'id': 1, 'username': 'admin', 'is_admin': true},
                'csrf_token': 'csrf',
              }),
              200,
              headers: {
                'set-cookie': '__Host-vorrat_session=opaque; HttpOnly; Secure',
              },
            );
          }
          if (expired) {
            return http.Response('{"detail":"authentication_required"}', 401);
          }
          if (request.url.path == '/api/stock/import.csv') {
            return http.Response('{"imported":1,"errors":[]}', 200);
          }
          if (request.url.path == '/api/locations') {
            return http.Response('{"id":1,"name":"Pantry"}', 201);
          }
          if (request.url.path == '/api/products/1/image') {
            return http.Response(
              '{"id":1,"name":"Rice","quantity_unit":"kg"}',
              200,
            );
          }
          return http.Response('', 204);
        }),
      );
      await api.login('admin', 'long-password-for-test');
      await api.createLocation('Pantry');
      await api.importStockCsv('name,amount\nRice,1');
      await api.restoreBackup([1, 2], 'backup.zip');
      await api.uploadProductImage(1, bytes: [1, 2], filename: 'photo.png');
      await api.loadImage('/uploads/photo.png');
      await api.download(api.backupDownloadUrl());
      for (final request in requests.skip(1)) {
        expect(request.headers['Cookie'], '__Host-vorrat_session=opaque');
        if (request.method == 'POST') {
          expect(request.headers['X-CSRF-Token'], 'csrf');
        }
      }
      await expectLater(
        api.download(Uri.parse('https://evil.example/backup')),
        throwsArgumentError,
      );
      expired = true;
      await expectLater(api.listLocations(), throwsA(isA<ApiException>()));
      expect(api.currentUser, isNull);
      api.dispose();
    },
  );

  test('changing server discards credentials and identity', () async {
    SharedPreferences.setMockInitialValues({});
    final settings = SettingsProvider();
    await settings.setServerUrl('https://first.example');
    http.Request? last;
    final api = ApiClient(
      settings,
      client: MockClient((request) async {
        last = request;
        return http.Response(
          '{"user":{"id":1},"csrf_token":"csrf"}',
          200,
          headers: {'set-cookie': '__Host-vorrat_session=secret; HttpOnly'},
        );
      }),
    );
    await api.login('admin', 'long-password-for-test');
    await settings.setServerUrl('https://second.example');
    expect(api.currentUser, isNull);
    await api.login('other', 'other-password-long');
    expect(last!.headers['Cookie'], isNull);
    expect(last!.headers['X-CSRF-Token'], isNull);
    api.dispose();
  });

  test(
    'an old sign-in response cannot restore identity after a server change',
    () async {
      SharedPreferences.setMockInitialValues({});
      final settings = SettingsProvider();
      await settings.setServerUrl('https://first.example');
      final pending = Completer<http.Response>();
      final started = Completer<void>();
      http.Request? second;
      final api = ApiClient(
        settings,
        client: MockClient((request) async {
          if (request.url.host == 'first.example') {
            started.complete();
            return pending.future;
          }
          second = request;
          return http.Response('{"user":{"id":2},"csrf_token":"new"}', 200);
        }),
      );
      final oldLogin = api.login('old-user', 'old-password-long');
      await started.future;
      final rejected = expectLater(oldLogin, throwsA(isA<StaleSessionResponse>()));
      await settings.setServerUrl('https://second.example');
      pending.complete(
        http.Response(
          '{"user":{"id":1},"csrf_token":"old"}',
          200,
          headers: {'set-cookie': '__Host-vorrat_session=old-secret; HttpOnly'},
        ),
      );
      await rejected;
      expect(api.currentUser, isNull);
      await api.login('new-user', 'new-password-long');
      expect(api.currentUser!['id'], 2);
      expect(second!.headers['Cookie'], isNull);
      expect(second!.headers['X-CSRF-Token'], isNull);
      api.dispose();
    },
  );
}
