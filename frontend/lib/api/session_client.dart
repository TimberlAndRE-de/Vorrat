import 'package:http/http.dart' as http;

class StaleSessionResponse extends http.ClientException {
  StaleSessionResponse() : super('Response belongs to an earlier identity');
}

/// A native session cookie lives only in memory. Web cookies remain HttpOnly
/// and are managed by the browser. Neither session nor CSRF is persisted.
class SessionClient extends http.BaseClient {
  final http.Client inner;
  final bool browser;
  String? credentialOrigin;
  String? csrfToken;
  String? _cookie;
  int _epoch = 0;

  SessionClient(this.inner, {this.browser = false});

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

  void clear() {
    _epoch++;
    csrfToken = null;
    _cookie = null;
  }

  @override
  Future<http.StreamedResponse> send(http.BaseRequest request) async {
    final epoch = _epoch;
    request.followRedirects = false;
    final uri = Uri.base.resolveUri(request.url);
    final trusted =
        uri.hasScheme &&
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
