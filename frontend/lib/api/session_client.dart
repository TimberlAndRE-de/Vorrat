import 'package:http/http.dart' as http;
import 'dart:convert';
import 'session_store.dart';
import 'session_store_browser.dart'
    if (dart.library.io) 'session_store_native.dart'
    as persistence;

class StaleSessionResponse extends http.ClientException {
  StaleSessionResponse() : super('Response belongs to an earlier identity');
}

/// Native cookies are stored only in platform-backed secure storage and bound
/// to the exact HTTPS origin. Web cookies remain exclusively browser-managed.
class SessionClient extends http.BaseClient {
  final http.Client inner;
  final bool browser;
  String? credentialOrigin;
  String? csrfToken;
  String? _cookie;
  int _epoch = 0;
  final SessionStore store;
  Future<void> _storage = Future.value();
  String? _restoredOrigin;
  bool pendingLogout = false;
  bool pendingLogoutAll = false;

  SessionClient(this.inner, {this.browser = false, SessionStore? store})
    : store = store ?? persistence.createSessionStore();

  Future<void> _persist(String? value, {bool keepLogout = false}) {
    final origin = credentialOrigin;
    if (origin == null) return Future.value();
    final operation = _storage.then((_) async {
      if (value == null && keepLogout) {
        final saved = await store.read(origin);
        if (saved != null) {
          try {
            final record = jsonDecode(saved);
            if (record is Map && record['logout'] == true) return;
          } on FormatException { /* Invalid metadata is safe to forget. */ }
        }
      }
      await store.write(origin, value);
    });
    // Keep ordering after a failed platform operation, but surface failure to
    // the initiating login/logout rather than falling back to plaintext.
    _storage = operation.catchError((Object _) {});
    return operation;
  }

  Future<void> restore(String origin) async {
    if (_restoredOrigin == origin) return;
    final epoch = _epoch;
    await _storage;
    final saved = await store.read(origin);
    if (epoch != _epoch || credentialOrigin != origin) {
      throw StaleSessionResponse();
    }
    if (saved != null) {
      final record = jsonDecode(saved) as Map<String, dynamic>;
      if (record['origin'] == origin) {
        pendingLogout = record['logout'] == true;
        pendingLogoutAll = record['all'] == true;
        final cookie = record['cookie'];
        if (!browser &&
            origin.startsWith('https://') &&
            cookie is String &&
            RegExp(
              r'^__Host-vorrat_session=[A-Za-z0-9_-]{43}$',
            ).hasMatch(cookie)) {
          _cookie = cookie;
        }
      } else {
        await _persist(null);
      }
    }
    _restoredOrigin = origin;
  }

  Future<void> remember() => _persist(
    jsonEncode({
      'origin': credentialOrigin,
      'logout': pendingLogout,
      'all': pendingLogoutAll,
      if (!browser &&
          credentialOrigin?.startsWith('https://') == true &&
          _cookie?.startsWith('__Host-') == true)
        'cookie': _cookie,
    }),
  );

  Future<void> markLogout({bool all = false}) {
    pendingLogout = true;
    pendingLogoutAll = all;
    final saved = remember();
    _epoch++;
    _cookie = null;
    csrfToken = null;
    _restoredOrigin = null;
    return saved;
  }

  Map<String, String> get sessionHeaders {
    final headers = <String, String>{};
    if (!browser && _cookie != null) {
      headers['Cookie'] = _cookie!;
    }
    if (csrfToken != null) {
      headers['X-CSRF-Token'] = csrfToken!;
    }
    return headers;
  }

  void invalidatePending() {
    _epoch++;
  }

  void clear({bool preservePendingLogout = false}) {
    _epoch++;
    csrfToken = null;
    _cookie = null;
    pendingLogout = false;
    pendingLogoutAll = false;
    _restoredOrigin = null;
    _persist(null, keepLogout: preservePendingLogout);
  }

  @override
  Future<http.StreamedResponse> send(http.BaseRequest request) async {
    final epoch = _epoch;
    request.followRedirects = false;
    final uri = Uri.base.resolveUri(request.url);
    final trusted =
        uri.hasScheme &&
        uri.userInfo.isEmpty &&
        uri.fragment.isEmpty &&
        ['http', 'https'].contains(uri.scheme) &&
        uri.origin == credentialOrigin;
    if (trusted) {
      request.followRedirects = false;
      if (!browser && _cookie != null) request.headers['Cookie'] = _cookie!;
      if (!['GET', 'HEAD', 'OPTIONS'].contains(request.method) &&
          csrfToken != null) {
        request.headers['X-CSRF-Token'] = csrfToken!;
      }
    }
    final response = await inner.send(request);
    bool current() =>
        epoch == _epoch && (!trusted || uri.origin == credentialOrigin);
    if (!current()) {
      await response.stream.listen((_) {}).cancel();
      throw StaleSessionResponse();
    }
    if (trusted &&
        !browser &&
        epoch == _epoch &&
        uri.origin == credentialOrigin) {
      final cookie = response.headers['set-cookie'];
      if (cookie != null) {
        final match = RegExp(
          r'(?:^|,\s*)((?:__Host-)?vorrat_session)=([^;]*)',
        ).firstMatch(cookie);
        if (match != null) {
          _cookie = match[2]!.isEmpty ? null : '${match[1]}=${match[2]}';
          await remember();
          if (!current()) throw StaleSessionResponse();
        }
      }
    }
    Stream<List<int>> guarded() async* {
      await for (final chunk in response.stream) {
        if (!current()) throw StaleSessionResponse();
        yield chunk;
      }
      if (!current()) throw StaleSessionResponse();
    }

    return http.StreamedResponse(
      guarded(),
      response.statusCode,
      contentLength: response.contentLength,
      request: response.request,
      headers: response.headers,
      reasonPhrase: response.reasonPhrase,
      isRedirect: response.isRedirect,
      persistentConnection: response.persistentConnection,
    );
  }

  @override
  void close() => inner.close();
}
