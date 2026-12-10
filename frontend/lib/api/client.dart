import 'dart:async';
import '../util/upload_image.dart';
import 'dart:convert';
import 'dart:typed_data';
import 'package:flutter/foundation.dart' show ChangeNotifier, kIsWeb;
import 'session_client.dart';
import 'session_store.dart';
import 'platform_client.dart'
    if (dart.library.html) 'platform_client_web.dart'
    as platform;

import 'package:http/http.dart' as http;

import '../l10n/app_localizations.dart';
import '../models/models.dart';
import '../state/settings_provider.dart';

class BarcodeLookupResult {
  final String source; // local | off | none
  final Product? localProduct;
  final ProductPrefill? prefill;
  final List<Map<String,dynamic>> dateCandidates;
  final String? canonicalBarcode, lot;

  BarcodeLookupResult({required this.source, this.localProduct, this.prefill, this.dateCandidates=const [], this.canonicalBarcode, this.lot});
}

bool isGs1Code(String code) => code.startsWith(']d2') || code.startsWith(']C1') || code.startsWith('(01)');

/// Thrown for any non-2xx response so callers' try/catch actually sees
/// backend errors instead of silently treating them as success.
class ApiException implements Exception {
  final int statusCode;
  final String body;

  ApiException(this.statusCode, this.body);

  @override
  String toString() => 'Request failed ($statusCode): $body';

  /// A short, user-facing reason for this failure -- for callers to show
  /// instead of [toString]'s raw `$statusCode: $body` (#250).
  ///
  /// FastAPI/Pydantic 422 responses shape [body] as
  /// `{"detail": [{"type": ..., "msg": ..., ...}, ...]}` -- a machine-shaped,
  /// English, validation error that leaks internal schema details if dumped
  /// verbatim into a translated UI (e.g. a German user seeing `String should
  /// have at least 1 character`). This maps the handful of validation `type`
  /// codes this app's own forms can actually trigger -- a required text
  /// field left empty (`string_too_short`, e.g. an empty product/location
  /// name), or a number that must be positive and finite (`greater_than`/
  /// `greater_than_equal`/`finite_number`, e.g. amount/price/thresholds) --
  /// to an already-translated string reused from elsewhere in the app,
  /// rather than adding a new one per case.
  ///
  /// A plain `{"detail": "..."}` string (this backend's own hand-written
  /// conflict/business-rule messages, e.g. "A product with this barcode
  /// already exists") is shown as-is: it's already short and human-readable,
  /// not a schema dump, so there's nothing to translate it into.
  ///
  /// Anything else -- a non-JSON body, or a validation `type` this app's
  /// forms don't expect to hit -- falls back to one generic localized
  /// message instead of the raw body.
  String reason(AppLocalizations l10n) {
    try {
      final code = (jsonDecode(body) as Map)['detail'];
      final message = switch (code) {
        'invalid_token_scopes' => l10n.tokenInvalidScopes,
        'invalid_token_expiry' => l10n.tokenInvalidExpiry,
        'invalid_image' => l10n.mediaInvalid,
        'invalid_input' => l10n.invalidInputGeneric,
        'inventory_busy' => l10n.inventoryBusy,
        'object_revision_changed' || 'object_lifetime_changed' || 'object_precondition_required' => l10n.objectConflict,
        'unit_change_has_amounts' => l10n.unitConflict,
        'incompatible_units' => l10n.mergeUnitConflict,
        'undo_product_unavailable' || 'undo_unit_changed' || 'undo_already_applied' => l10n.undoUnavailable,
        'user_not_found' || 'json_required' => l10n.authRequestFailed,
        'invalid_credentials' => l10n.authInvalidCredentials,
        'authentication_required' => l10n.authSessionExpired,
        'login_rate_limited' => l10n.authRateLimited,
        'last_administrator' => l10n.authLastAdministrator,
        'invalid_username' => l10n.authUsernameInvalid,
        'password_length' => l10n.authPasswordLength,
        'username_exists' => l10n.authUsernameExists,
        'invalid_current_password' => l10n.authCurrentPasswordInvalid,
        'https_required' => l10n.authHttpsRequired,
        'administrator_required' ||
        'origin_rejected' ||
        'csrf_rejected' => l10n.authAccessDenied,
        _ => null,
      };
      if (message != null) return message;
    } catch (_) {
      /* Existing validation errors are handled below. */
    }

    try {
      final decoded = jsonDecode(body);
      if (decoded is Map<String, dynamic>) {
        final detail = decoded['detail'];
        if (detail is List && detail.isNotEmpty && detail.first is Map) {
          switch ((detail.first as Map)['type']) {
            case 'string_too_short':
              return l10n.nameRequired;
            case 'greater_than':
            case 'greater_than_equal':
            case 'finite_number':
              return l10n.amountInvalid;
          }
        } else if (detail is String && detail.isNotEmpty) {
          return detail;
        }
      }
    } catch (_) {
      // Not JSON, or not the shape we expect -- fall through to generic.
    }
    return l10n.invalidInputGeneric;
  }
}

/// `error is ApiException ? error.reason(l10n) : '$error'` -- the one
/// non-[ApiException] case call sites still fall back to (a
/// [TimeoutException] etc., which has no friendlier form to offer).
String apiFailureReason(Object error, AppLocalizations l10n) {
  return error is ApiException ? error.reason(l10n) : '$error';
}

/// Throws [ApiException] unless [res] is 2xx, and otherwise hands it back --
/// so every verb helper below can wrap its own response and no call site can
/// forget the check.
http.Response _checked(http.Response res) {
  if (res.statusCode < 200 || res.statusCode >= 300) {
    throw ApiException(res.statusCode, res.body);
  }
  return res;
}

class ApiClient extends ChangeNotifier {
  final SettingsProvider settings;
  final Map<int,String> _undoIdentities={};
  Map<String,String> _intent(Object? expected) {
    String kind; int id; String? owner; int revision;
    if(expected is Product){kind='product';id=expected.id;owner=expected.productUuid;revision=expected.revision;}
    else if(expected is StockItem){kind='stock';id=expected.id;owner=expected.batchUuid;revision=expected.revision;}
    else if(expected is ShoppingListItem){kind='shopping';id=expected.id;owner=expected.itemUuid;revision=expected.revision;}
    else {throw StateError('Refresh and review the object before changing it');}
    if(owner==null)throw StateError('Object lifetime unavailable; refresh first');
    return {'X-Vorrat-Objects':jsonEncode({'$kind:$id':[owner,revision]})};
  }
  Map<String,String> _references(Map<String,dynamic> payload, [Map<String,String>? headers]) {
    final objects = headers == null ? <String,dynamic>{} : jsonDecode(headers['X-Vorrat-Objects']!) as Map<String,dynamic>;
    for (final (field, kind, uuid) in [('location_id','location','location_uuid'),
      ('default_location_id','location','default_location_uuid'),('category_id','category','category_uuid')]) {
      final id=payload[field];
      if(id==null) continue;
      final identity=payload[uuid];
      if(identity is! String || identity.isEmpty) throw StateError('Reference lifetime unavailable; refresh and select again');
      objects['$kind:$id']=identity;
    }
    return {'X-Vorrat-Objects':jsonEncode(objects)};
  }
  Map<String,String> _namedIntent(String kind,int id,String? uuid) {
    if(uuid==null || uuid.isEmpty) throw StateError('Reference lifetime unavailable; refresh first');
    return {'X-Vorrat-Objects':jsonEncode({'$kind:$id':uuid})};
  }
  Map<String,dynamic> _bulkTargets(List<int> ids,List<StockItem>? expected) {
    if(expected==null)throw StateError('Selection snapshot required');
    final targets={for(final row in expected) '${row.id}':[row.batchUuid,row.revision]};
    if(ids.any((id)=>!targets.containsKey('$id')||targets['$id']![0]==null))throw StateError('Selection lifetime unavailable');
    return targets;
  }


  late final SessionClient _transport;
  Map<String, dynamic>? currentUser;
  int identityVersion = 0;
  bool sessionChecked = false;
  bool sessionLoading = false;
  static const defaultPreferences = <String, String>{
    'sort': 'bestBeforeDate',
    'view': 'flat',
    'language': 'system',
    'appearance': 'system',
  };
  Map<String, String> personalPreferences = {...defaultPreferences};
  bool preferencesLoaded = false;
  bool _preferencesAttempted = false;
  String? _preferenceOwner;
  String? preferencesError;
  int _preferenceGeneration = 0;
  Future<void> _preferenceWrites = Future.value();
  bool _disposed = false;
  bool _identityBusy = false;
  Completer<void>? _identityTransition;
  late String _server;

  ApiClient(this.settings, {http.Client? client, SessionStore? sessionStore}) {
    _transport = SessionClient(
      client ?? platform.createClient(),
      browser: kIsWeb,
      store: sessionStore,
    );
    _server = settings.serverUrl;
    settings.addListener(_settingsChanged);
  }

  void _settingsChanged() {
    if (_server != settings.serverUrl) {
      _server = settings.serverUrl;
      clearAuthentication(preservePendingLogout: true);
      sessionChecked = false;
    }
  }

  void clearAuthentication({bool preservePendingLogout = false}) {
    _imageCache.clear();
    _resetPersonalPreferences();
    sessionChecked = true;
    currentUser = null;
    _transport.clear(preservePendingLogout: preservePendingLogout);
    identityVersion++;
    notifyListeners();
  }

  http.Response _check(http.Response response) {
    if (response.statusCode == 401) clearAuthentication();
    return _checked(response);
  }

  Future<T> _transition<T>(Future<T> Function() action) async {
    if (_identityBusy) {
      throw StateError('An identity transition is already running');
    }
    _identityBusy = true;
    final transition=Completer<void>();
    _identityTransition=transition;
    try {
      return await action();
    } finally {
      _identityBusy = false;
      transition.complete();
      if(identical(_identityTransition,transition))_identityTransition=null;
    }
  }

  Future<void> loadSession() => _transition(() async {
    if (!kIsWeb && settings.serverUrl.isEmpty) {
      sessionChecked = true;
      notifyListeners();
      return;
    }
    final generation = identityVersion;
    sessionLoading = true;
    sessionChecked = false;
    notifyListeners();
    try {
      await _restoreTransport();
      if (_transport.pendingLogout) {
        await _drainPendingLogout();
        if (generation != identityVersion) throw StaleSessionResponse();
        sessionChecked = true;
        notifyListeners();
        return;
      }
      final data =
          jsonDecode((await _get('/api/auth/session')).body)
              as Map<String, dynamic>;
      if (generation != identityVersion) throw StaleSessionResponse();
      _transport.csrfToken = data['csrf_token'] as String;
      final verified=data['user'] as Map<String,dynamic>;
      final previous=currentUser;
      final sameIdentity=previous!=null && verified['account_id'] is String &&
          (verified['account_id'] as String).isNotEmpty &&
          ['account_id','id','username','is_admin'].every((key)=>previous[key]==verified[key]);
      sessionChecked = true;
      currentUser = verified;
      // A verified same-account resume must not dispose camera/gallery drafts.
      // Missing/different account identity or changed privileges still invalidate
      // every pending response and identity-keyed subtree, as does a 401.
      if(!sameIdentity){identityVersion++;_transport.invalidatePending();}
      notifyListeners();
    } catch (error) {
      if (generation == identityVersion &&
          !(error is ApiException && error.statusCode == 401)) {
        sessionChecked =
            false; // Credential retained, identity not usable offline.
        notifyListeners();
      }
      rethrow;
    } finally {
      sessionLoading = false;
      notifyListeners();
    }
  });

  Future<void> _restoreTransport() async {
    final origin = Uri.base.resolveUri(_uri('/api/health')).origin;
    await _transport.restore(origin);
  }

  Future<void> _drainPendingLogout() async {
    final generation = identityVersion;
    final session = await _transport
        .get(_uri('/api/auth/session'))
        .timeout(_timeout);
    if (generation != identityVersion) throw StaleSessionResponse();
    if (session.statusCode != 401) {
      _checked(session);
      _transport.csrfToken =
          (jsonDecode(session.body) as Map<String, dynamic>)['csrf_token']
              as String;
      final response = await _transport
          .post(
            _uri(
              _transport.pendingLogoutAll
                  ? '/api/auth/logout-all'
                  : '/api/auth/logout',
            ),
          )
          .timeout(_timeout);
      if (generation != identityVersion) throw StaleSessionResponse();
      if (response.statusCode != 401) _checked(response);
    }
    _transport.clear();
  }

  DateTime? _lastActivity;
  bool _activityPending = false;
  Future<void> recordActivity() async {
    if (currentUser == null ||
        !sessionChecked ||
        _identityBusy ||
        _activityPending) {
      return;
    }
    final now = DateTime.now();
    if (_lastActivity != null &&
        now.difference(_lastActivity!) < const Duration(seconds: 60)) {
      return;
    }
    _activityPending = true;
    try {
      await _post('/api/auth/activity');
      _lastActivity = now;
    } catch (_) {
      /* A 401 clears identity; network failure keeps credentials. */
    } finally {
      _activityPending = false;
    }
  }

  Future<void> login(String username, String password) => _transition(() async {
    _resetPersonalPreferences();
    // Invalidate data/probes from the previous identity before authenticating.
    if (currentUser != null) {
      currentUser = null;
      identityVersion++;
      notifyListeners();
    }
    _transport.invalidatePending();
    final generation = identityVersion;
    try {
      await _restoreTransport();
      if (_transport.pendingLogout) await _drainPendingLogout();
      if (generation != identityVersion) throw StaleSessionResponse();
      final data =
          jsonDecode(
                (await _post('/api/auth/login', {
                  'username': username,
                  'password': password,
                })).body,
              )
              as Map<String, dynamic>;
      if (generation != identityVersion) throw StaleSessionResponse();
      _transport.csrfToken = data['csrf_token'] as String;
      _transport.pendingLogout = false;
      _transport.pendingLogoutAll = false;
      await _transport.remember();
      if (generation != identityVersion) throw StaleSessionResponse();
      sessionChecked = true;
      currentUser = data['user'] as Map<String, dynamic>;
      identityVersion++;
      _transport.invalidatePending();
      notifyListeners();
    } catch (_) {
      if (generation == identityVersion && !_transport.pendingLogout) {
        _transport.clear();
      }
      rethrow;
    }
  });

  Future<void> logout({bool all = false}) => _transition(() async {
    final uri = _uri(all ? '/api/auth/logout-all' : '/api/auth/logout');
    final headers = _transport.sessionHeaders;
    // Hide private UI and invalidate in-flight reads immediately, even offline.
    final saved = _transport.markLogout(all: all);
    currentUser = null;
    _resetPersonalPreferences();
    sessionChecked = true;
    identityVersion++;
    final generation = identityVersion;
    notifyListeners();
    Object? storageError;
    try {
      await saved;
    } catch (error) {
      storageError = error;
    }
    if (generation != identityVersion) throw StaleSessionResponse();
    await _request(
      () => _transport.post(uri, headers: headers).timeout(_timeout),
    );
    _transport.clear();
    if (storageError != null) {
      throw StateError('Session revoked; secure storage requires attention');
    }
  });

  Future<void> changePassword(String current, String next) async {
    await _post('/api/auth/password', {
      'current_password': current,
      'new_password': next,
    });
    clearAuthentication();
  }

  Future<List<Map<String, dynamic>>> users() async =>
      (jsonDecode((await _get('/api/auth/users')).body) as List)
          .cast<Map<String, dynamic>>();

  Future<void> createUser(String name, String password, bool admin) async {
    await _post('/api/auth/users', {
      'username': name,
      'password': password,
      'is_admin': admin,
    });
  }

  Future<void> updateUser(int id, Map<String, dynamic> changes) async {
    await _patch('/api/auth/users/$id', changes);
    if (currentUser?['id'] == id) clearAuthentication();
  }

  Future<void> deleteUser(int id) async {
    await _delete('/api/auth/users/$id');
    if (currentUser?['id'] == id) clearAuthentication();
  }

  Future<Uint8List> download(Uri url) async {
    final expected = Uri.base.resolveUri(_uri('/api/health'));
    if (url.origin != expected.origin || url.userInfo.isNotEmpty) {
      throw ArgumentError('Unexpected download origin');
    }
    return (await _request(
      () => _transport.get(url).timeout(_uploadTimeout),
    )).bodyBytes;
  }

  final _imageCache=<String,Future<Uint8List>>{};
  int _imageEpoch=-1;
  Future<Uint8List> loadImage(String url) {
    if(_imageEpoch!=identityVersion){_imageCache.clear();_imageEpoch=identityVersion;}
    final key='$identityVersion:$url';
    if(_imageCache.containsKey(key))return _imageCache[key]!;
    if(_imageCache.length>=24)_imageCache.remove(_imageCache.keys.first);
    final result=_loadImage(url);
    _imageCache[key]=result;
    result.then((bytes){if(bytes.length>512*1024)_imageCache.remove(key);},onError:(Object error){_imageCache.remove(key);});
    return result;
  }
  Future<Uint8List> _loadImage(String url) async {
    final generation = identityVersion;
    final uri = Uri.parse(resolveImageUrl(url));
    final backend = Uri.base.resolveUri(_uri('/api/health'));
    if (!['http', 'https'].contains(uri.scheme) ||
        uri.userInfo.isNotEmpty ||
        uri.fragment.isNotEmpty) {
      throw ArgumentError('Unsafe image URL');
    }
    final private = uri.origin == backend.origin;
    if (private &&
        (!RegExp(r'^(?:/uploads/[A-Za-z0-9][A-Za-z0-9_.-]*|/api/batch-photos/[a-f0-9]{32}/(?:image|thumbnail)|/api/legacy-product-images/[A-Za-z0-9-]{1,64}/image)$').hasMatch(uri.path) ||
            (uri.query.isNotEmpty && !(uri.path.startsWith('/uploads/') && uri.query=='thumbnail=1')) ||
            uri.path.contains('..'))) {
      throw ArgumentError('Unexpected private image path');
    }
    // Public images have their own non-credentialed client, and no redirect may
    // turn an external URL into a private API/media request.
    final publicClient = private ? null : http.Client();
    try {
      final request = http.Request('GET', uri)..followRedirects = false;
      final response = await (private ? _transport : publicClient!)
          .send(request)
          .timeout(_timeout);
      if (generation != identityVersion) throw StaleSessionResponse();
      if (private) {
        _check(http.Response('', response.statusCode));
      } else {
        _checked(http.Response('', response.statusCode));
      }
      final bytes = BytesBuilder(copy: false);
      await for (final chunk in response.stream.timeout(_timeout)) {
        if (generation != identityVersion) throw StaleSessionResponse();
        if (bytes.length + chunk.length > 10 * 1024 * 1024) {
          throw ApiException(413, 'Image too large');
        }
        bytes.add(chunk);
      }
      if (generation != identityVersion) throw StaleSessionResponse();
      return bytes.takeBytes();
    } finally {
      publicClient?.close();
    }
  }

  Future<List<Map<String, dynamic>>> integrationTokens() async =>
      (jsonDecode((await _get('/api/auth/tokens')).body) as List)
          .cast<Map<String, dynamic>>();

  Future<Map<String, dynamic>> createIntegrationToken(
    String name,
    List<String> scopes,
    DateTime expiry,
  ) async =>
      jsonDecode(
            (await _post('/api/auth/tokens', {
              'name': name,
              'scopes': scopes,
              'expires_at': expiry.millisecondsSinceEpoch ~/ 1000,
            })).body,
          )
          as Map<String, dynamic>;

  Future<void> revokeIntegrationToken(int id) async {
    await _delete('/api/auth/tokens/$id');
  }

  @override
  void dispose() {
    _disposed = true;
    _preferenceGeneration++;
    settings.removeListener(_settingsChanged);
    _transport.close();
    super.dispose();
  }

  void _resetPersonalPreferences() {
    _undoIdentities.clear();
    personalPreferences = {...defaultPreferences};
    preferencesLoaded = false;
    _preferencesAttempted = false;
    _preferenceOwner = null;
    preferencesError = null;
    _preferenceGeneration++;
  }

  /// Called after validated identity is visible, never adopts device/legacy
  /// settings. Deferred notification avoids provider updates during build.
  void ensurePersonalPreferences() {
    if (currentUser == null || !sessionChecked || _disposed) return;
    final server = Uri.base.resolveUri(_uri('/api/health'));
    final origin = ['https', 'http'].contains(server.scheme)
        ? server.origin
        : 'unconfigured';
    final owner = '$origin:${currentUser!['account_id'] ?? currentUser!['id']}';
    if (_preferenceOwner != owner) {
      _resetPersonalPreferences();
      _preferenceOwner = owner;
    }
    if (_preferencesAttempted) return;
    _preferencesAttempted = true;
    Future.microtask(loadPersonalPreferences);
  }

  Future<void> loadPersonalPreferences() async {
    if (currentUser == null || !sessionChecked || _disposed) return;
    final identity = identityVersion, generation = ++_preferenceGeneration;
    _preferencesAttempted = true;
    try {
      final response = await _get('/api/auth/preferences');
      if (_disposed ||
          identity != identityVersion ||
          generation != _preferenceGeneration) {
        return;
      }
      personalPreferences = Map<String, String>.from(
        jsonDecode(response.body) as Map,
      );
      preferencesLoaded = true;
      preferencesError = null;
    } catch (error) {
      if (_disposed ||
          identity != identityVersion ||
          generation != _preferenceGeneration) {
        return;
      }
      preferencesError = 'unavailable';
    }
    if (!_disposed) notifyListeners();
  }

  Future<void> savePersonalPreferences(
    Map<String, String> changes, {
    bool reset = false,
  }) {
    final identity = identityVersion;
    final owner = currentUser?['account_id'] ?? currentUser?['id'];
    final destination = _uri('/api/auth/preferences');
    final operation = _preferenceWrites.then((_) async {
      if (_disposed || _identityBusy || identity != identityVersion ||
          owner == null || owner != (currentUser?['account_id'] ?? currentUser?['id'])) {
        throw StaleSessionResponse();
      }
      final generation = ++_preferenceGeneration;
      try {
        // Bind intent independently of whichever browser cookie is current at
        // dispatch. The server compares this with the validated account; it is
        // an assertion, never an identity selector or authentication credential.
        final headers = {'X-Vorrat-Account': '$owner', 'content-type': 'application/json'};
        final response = await _request(() => (reset
            ? _transport.delete(destination, headers: headers)
            : _transport.patch(destination, headers: headers, body: jsonEncode(changes))).timeout(_timeout));
        if (_disposed ||
            identity != identityVersion ||
            generation != _preferenceGeneration) {
          throw StaleSessionResponse();
        }
        personalPreferences = Map<String, String>.from(
          jsonDecode(response.body) as Map,
        );
        preferencesLoaded = true;
        preferencesError = null;
        notifyListeners();
      } catch (error) {
        if (!_disposed &&
            identity == identityVersion &&
            generation == _preferenceGeneration) {
          preferencesError = 'unavailable';
          notifyListeners();
        }
        rethrow;
      }
    });
    _preferenceWrites = operation.catchError((Object _) {});
    return operation;
  }

  Future<Map<String, dynamic>> householdActivity({
    String? cursor,
    String? actor,
    String? kind,
    String? product,
  }) async =>
      jsonDecode(
            (await _get('/api/activity', {
              'limit': '30',
              'cursor': ?cursor,
              'actor_id': ?actor,
              'kind': ?kind,
              if(product=='unknown') 'unknown_product':'true' else 'product_uuid': ?product,
            })).body,
          )
          as Map<String, dynamic>;

  Future<List<Map<String, dynamic>>> activityOptions(
    String type, {
    String search = '',
  }) async {
    if (!{'actors', 'products'}.contains(type)) {
      throw ArgumentError('Invalid activity options');
    }
    return (jsonDecode(
              (await _get('/api/activity/$type', {'search': search})).body,
            )
            as List)
        .cast<Map<String, dynamic>>();
  }

  /// Applied to every request issued through [_get]/[_post]/[_patch]/[_delete]
  /// so a slow or wedged connection surfaces as a catchable [TimeoutException]
  /// instead of leaving a spinner or disabled save action pending forever
  /// (#233). [checkHealth] keeps its own shorter, self-contained timeout.
  static const Duration _timeout = Duration(seconds: 15);

  /// CSV imports and image uploads allow time for bounded user transfers.
  static const Duration _uploadTimeout = Duration(minutes: 10);

  // An empty server URL uses the web app origin. Native apps and local
  // development configure the backend URL in Settings.
  String get _baseUrl => settings.serverUrl;

  Uri _uri(String path, [Map<String, String>? query]) {
    // Join API paths to the configured backend or the web document base.
    final relativePath = path.startsWith('/') ? path.substring(1) : path;
    final full = _baseUrl.isEmpty ? relativePath : '$_baseUrl/$relativePath';
    final uri = Uri.parse(full).replace(queryParameters: query);
    final resolved = Uri.base.resolveUri(uri);
    if (['http', 'https'].contains(resolved.scheme)) {
      _transport.credentialOrigin = resolved.origin;
    }
    return uri;
  }

  // Shared request helpers (#233): every call site funnels through one of
  // these four instead of calling package:http directly, so the bounded
  // [_timeout] lives in exactly one place per verb rather than being
  // sprinkled across every call site.
  Future<http.Response> _request(
    Future<http.Response> Function() send, {
    bool allowNotFound = false,
  }) async {
    final generation = identityVersion;
    final response = await send();
    if (generation != identityVersion) throw StaleSessionResponse();
    if (allowNotFound && response.statusCode == 404) return response;
    return _check(response);
  }

  Future<http.Response> _get(String path, [Map<String, String>? query]) =>
      _request(() => _transport.get(_uri(path, query)).timeout(_timeout));

  Future<http.Response> _post(String path, [Object? body, Map<String,String>? extra]) => _request(
    () => _transport
        .post(
          _uri(path),
          headers: {'content-type': 'application/json',...?extra},
          body: body == null ? null : jsonEncode(body),
        )
        .timeout(_timeout),
  );

  Future<http.Response> _patch(String path, Object body, [Map<String,String>? extra]) => _request(
    () => _transport
        .patch(
          _uri(path),
          headers: {'content-type': 'application/json',...?extra},
          body: jsonEncode(body),
        )
        .timeout(_timeout),
  );

  Future<http.Response> _delete(String path, [Map<String,String>? extra]) =>
      _request(() => _transport.delete(_uri(path),headers:extra).timeout(_timeout));

  Future<http.Response> _multipart(http.MultipartRequest request,{Duration timeout=_uploadTimeout}) =>
      _request(()=>_transport.send(request).then((response)=>http.Response.fromStream(response)).timeout(timeout));

  /// Returns the decoded /api/health body (includes "version"), or null if
  /// the server couldn't be reached — lets callers show which version is
  /// actually running instead of just a yes/no reachability check.
  Future<Map<String, dynamic>?> checkHealth() async {
    try {
      final res = await _request(
        () => _transport
            .get(_uri('/api/health'))
            .timeout(const Duration(seconds: 5)),
      );
      if (res.statusCode != 200) return null;
      return jsonDecode(res.body) as Map<String, dynamic>;
    } catch (_) {
      return null;
    }
  }

  Future<List<Location>> listLocations() async {
    final res = await _get('/api/locations');
    final list = jsonDecode(res.body) as List;
    return list.map((e) => Location.fromJson(e)).toList();
  }

  Future<Location> createLocation(String name) async {
    final res = await _post('/api/locations', {'name': name});
    return Location.fromJson(jsonDecode(res.body));
  }

  Future<Location> renameLocation(int id, String name,{String? locationUuid}) async {
    final res = await _patch('/api/locations/$id', {'name': name},_namedIntent('location',id,locationUuid));
    return Location.fromJson(jsonDecode(res.body));
  }

  Future<void> deleteLocation(int id,{String? locationUuid}) async {
    await _delete('/api/locations/$id',_namedIntent('location',id,locationUuid));
  }

  Future<List<Category>> listCategories({int? limit, int? offset}) async {
    final query = <String, String>{};
    if (limit != null) query['limit'] = '$limit';
    if (offset != null) query['offset'] = '$offset';
    final res = await _get('/api/categories', query);
    final list = jsonDecode(res.body) as List;
    return list.map((e) => Category.fromJson(e)).toList();
  }

  Future<Category> createCategory(String name) async {
    final res = await _post('/api/categories', {'name': name});
    return Category.fromJson(jsonDecode(res.body));
  }

  Future<Category> renameCategory(int id, String name,{String? categoryUuid}) async {
    final res = await _patch('/api/categories/$id', {'name': name},_namedIntent('category',id,categoryUuid));
    return Category.fromJson(jsonDecode(res.body));
  }

  Future<void> deleteCategory(int id,{String? categoryUuid}) async {
    await _delete('/api/categories/$id',_namedIntent('category',id,categoryUuid));
  }

  Future<Product> createProduct(Map<String, dynamic> payload) async {
    final res = await _post('/api/products', payload,_references(payload));
    return Product.fromJson(jsonDecode(res.body));
  }

  Future<List<Product>> listProducts({
    String? search,
    int? limit,
    int? offset,
  }) async {
    final query = <String, String>{};
    if (search != null && search.isNotEmpty) query['search'] = search;
    if (limit != null) query['limit'] = '$limit';
    if (offset != null) query['offset'] = '$offset';
    final res = await _get('/api/products', query);
    final list = jsonDecode(res.body) as List;
    return list.map((e) => Product.fromJson(e)).toList();
  }

  Future<Product> getProduct(int id) async {
    final res = await _get('/api/products/$id');
    return Product.fromJson(jsonDecode(res.body));
  }

  Future<Product> updateProduct(int id, Map<String, dynamic> payload,{Product? expected}) async {
    final res = await _patch('/api/products/$id', payload,_references(payload,_intent(expected)));
    return Product.fromJson(jsonDecode(res.body));
  }

  /// Transfer live stock, shopping references and barcodes; retain the source
  /// tombstone and original historical records. Units must match exactly.
  Future<Product> mergeProduct(int id, int intoProductId,{Product? expected,Product? into}) async {
    final res = await _post('/api/products/$id/merge', {
      'into_product_id': intoProductId,'into_product_uuid':into?.productUuid,'into_revision':into?.revision,
    },_intent(expected));
    return Product.fromJson(jsonDecode(res.body));
  }

  Future<void> deleteProduct(int id,{Product? expected}) async {
    await _delete('/api/products/$id',_intent(expected));
  }

  /// Adds an alternate/extra scannable code for this product (#208) -- e.g.
  /// a different pack size or a regional/reprinted barcode -- so a later
  /// [lookupBarcode] on that code resolves to this same product instead of
  /// offering to create a duplicate. Throws [ApiException] (409) if the code
  /// is already used as this or another product's barcode.
  Future<Product> addProductBarcode(int id, String code,{Product? expected}) async {
    final res = await _post('/api/products/$id/barcodes', {'code': code},_intent(expected));
    return Product.fromJson(jsonDecode(res.body));
  }

  Future<Product> removeProductBarcode(int id, String code,{Product? expected}) async {
    final res = await _delete(
      '/api/products/$id/barcodes/${Uri.encodeComponent(code)}',_intent(expected),
    );
    return Product.fromJson(jsonDecode(res.body));
  }

  /// Re-fetches this product's Open Food Facts listing (bypassing the
  /// local-DB-first check [lookupBarcode] does) for the caller to review
  /// and apply via [updateProduct].
  Future<Map<String, dynamic>> refreshProductFromOff(int id,{Product? expected}) async {
    final res = await _post('/api/products/$id/refresh-from-off',null,_intent(expected));
    return jsonDecode(res.body) as Map<String, dynamic>;
  }

  /// Uploads a custom product photo (#210), for products with no Open Food
  /// Facts image_url to fall back to. The only multipart call site in this
  /// client -- every other POST/PATCH sends JSON -- so it doesn't go through
  /// [_post]. Takes raw [bytes] rather than an image_picker XFile so this
  /// file stays free of a picker-package dependency; [filename] is only used
  /// to guess a content type via [_imageContentType] (the backend never
  /// trusts the name itself for the saved path). Throws [ApiException] (415)
  /// if the backend rejects the guessed content type as non-image.
  Future<Map<String, dynamic>> uploadBatchPhoto(
    int id, {
    required List<int> bytes,
    required String filename,
    String caption = '',
    String purpose = 'general',
    String? owner,
    void Function(double)? onProgress,
  }) async {
    final request =
        _PhotoUploadRequest('POST', _uri('/api/stock/$id/photos'), onProgress)
          ..fields.addAll({'caption': caption, 'purpose': purpose})
          ..headers.addAll({'X-Vorrat-Batch': ?owner})
          ..files.add(
            http.MultipartFile.fromBytes(
              'file',
              bytes,
              filename: filename,
              contentType: uploadImageType(bytes),
            ),
          );
    final res = await _multipart(request);
    return jsonDecode(res.body) as Map<String, dynamic>;
  }

  Future<List<Map<String, dynamic>>> batchPhotos(int id, {String? owner}) async => (jsonDecode((await _request(() => _transport.get(_uri('/api/stock/$id/photos'), headers: {'X-Vorrat-Batch': ?owner}).timeout(_timeout))).body) as List).cast<Map<String, dynamic>>();
  Future<void> deleteBatchPhoto(int id, String photo, {String? owner}) async { await _request(() => _transport.delete(_uri('/api/stock/$id/photos/$photo'), headers: {'X-Vorrat-Batch': ?owner}).timeout(_timeout)); }
  Future<List<Map<String, dynamic>>> legacyPhotos(int product, {String? owner}) async => (jsonDecode((await _get('/api/legacy-product-images', {'product_id': '$product', 'product_uuid': ?owner})).body) as List).cast<Map<String, dynamic>>();
  Future<void> assignLegacyPhoto(int id, String legacy, {String? owner}) async { await _request(() => _transport.post(_uri('/api/stock/$id/photos/from-legacy'), headers: {'content-type': 'application/json', 'X-Vorrat-Batch': ?owner}, body: jsonEncode({'legacy_id': legacy})).timeout(_timeout)); }

  /// Resolves a possibly-relative `image_url` (a locally uploaded photo,
  /// e.g. "/uploads/3-ab12cd34.jpg") the same way [exportStockCsvUrl] et al.
  /// resolve API paths -- against an explicit server URL when configured, or
  /// against the page's own location otherwise. Open
  /// Food Facts URLs are already absolute and pass through unchanged.
  String resolveImageUrl(String imageUrl) {
    final absolute = Uri.parse(imageUrl);
    if (absolute.hasScheme) return imageUrl;
    if (imageUrl.startsWith('//')) {
      throw ArgumentError('Network-path image URL');
    }
    final uri = _uri(imageUrl);
    return (uri.hasScheme ? uri : Uri.base.resolveUri(uri)).toString();
  }

  Future<List<StockItem>> listStock({
    int? locationId,
    int? productId,
    String? search,
    int? expiringWithinDays,
    int? categoryId,
    int? limit,
    int? offset,
  }) async {
    final query = <String, String>{};
    if (locationId != null) query['location_id'] = '$locationId';
    if (productId != null) query['product_id'] = '$productId';
    if (search != null && search.isNotEmpty) query['search'] = search;
    if (expiringWithinDays != null) {
      query['expiring_within_days'] = '$expiringWithinDays';
    }
    if (categoryId != null) query['category_id'] = '$categoryId';
    if (limit != null) query['limit'] = '$limit';
    if (offset != null) query['offset'] = '$offset';
    final res = await _get('/api/stock', query);
    final list = jsonDecode(res.body) as List;
    return list.map((e) => StockItem.fromJson(e)).toList();
  }

  Future<void> addStock(Map<String, dynamic> payload) async {
    await _post('/api/stock', payload,_references(payload));
  }
  Future<Map<String, dynamic>> addStockWithId(Map<String, dynamic> payload) async => jsonDecode((await _post('/api/stock', payload,_references(payload))).body) as Map<String, dynamic>;

  /// Partial update of one batch. The alternative -- delete and re-add --
  /// writes a `spoiled` consumption-log row, so correcting a typo showed up
  /// as food waste that never happened (#319).
  Future<void> updateStock(int id, Map<String, dynamic> payload,{StockItem? expected}) async {
    await _patch('/api/stock/$id', payload,_references(payload,_intent(expected)));
  }

  Future<void> deleteStock(int id,{StockItem? expected}) async {
    await _delete('/api/stock/$id',_intent(expected));
  }

  /// Returns the id of the ConsumptionLog row the backend wrote for this
  /// consume -- callers that offer an Undo action need it to later call
  /// [undoConsumeStock] (#160).
  Future<int> consumeStock(
    int id,
    double amount, {
    String reason = 'used',
  StockItem? expected,
}) async {
    final res = await _post('/api/stock/$id/consume', {
      'amount': amount,
      'reason': reason,
    },_intent(expected));
    final data=jsonDecode(res.body) as Map<String,dynamic>;
    _undoIdentities[data['consumption_log_id'] as int]=data['operation_uuid'] as String;
    return (jsonDecode(res.body) as Map<String, dynamic>)['consumption_log_id']
        as int;
  }

  /// Restore once using the captured operation UUID. Retained server receipts
  /// make a lost-response retry idempotent. Undone records no longer count
  /// toward usage/waste reports. Identity/server resets forget local receipts.
  Future<void> undoConsumeStock(int logId) async {
    final operation=_undoIdentities[logId];
    if(operation==null)throw StateError('Undo operation identity unavailable');
    await _post('/api/stock/undo/$logId',const {},{'X-Vorrat-Operation':operation});
  }

  /// Fully consumes (whole remaining amount) every listed entry, logged like
  /// [consumeStock] would for each. Returns the number consumed. Backend is
  /// all-or-nothing: if any id doesn't exist, nothing is changed and this
  /// throws [ApiException] instead.
  Future<int> bulkConsumeStock(
    List<int> entryIds, {
    String reason = 'used',
  List<StockItem>? expected,
}) async {
    final res = await _post('/api/stock/bulk/consume', {
      'entry_ids': entryIds,'targets':_bulkTargets(entryIds,expected),
      'reason': reason,
    });
    return (jsonDecode(res.body) as Map<String, dynamic>)['consumed'] as int;
  }

  /// Deletes every listed entry (logged as 'spoiled', matching [deleteStock]).
  /// Returns the number deleted. All-or-nothing like [bulkConsumeStock].
  Future<int> bulkDeleteStock(List<int> entryIds,{List<StockItem>? expected}) async {
    final res = await _post('/api/stock/bulk/delete', {'entry_ids': entryIds,'targets':_bulkTargets(entryIds,expected)});
    return (jsonDecode(res.body) as Map<String, dynamic>)['deleted'] as int;
  }

  /// Moves every listed entry to [locationId]. Returns the number moved.
  /// All-or-nothing like [bulkConsumeStock]; also throws if [locationId]
  /// doesn't exist.
  Future<int> bulkMoveStock(List<int> entryIds, int locationId,{List<StockItem>? expected, String? locationUuid}) async {
    final res = await _post('/api/stock/bulk/move', {
      'entry_ids': entryIds,'targets':_bulkTargets(entryIds,expected),
      'location_id': locationId,
    },_namedIntent('location',locationId,locationUuid));
    return (jsonDecode(res.body) as Map<String, dynamic>)['moved'] as int;
  }

  /// Batches removed via [consumeStock] or [deleteStock] since [since] (if
  /// given), most-recent-first -- used for the "N wasted this month" summary.
  Future<List<ConsumptionLogEntry>> listConsumptionLog({
    DateTime? since,
    DateTime? until,
    String? reason,
  }) async {
    final query = <String, String>{};
    if (since != null) {
      query['since'] = since.toIso8601String().split('T').first;
    }
    if (until != null) {
      query['until'] = until.toIso8601String().split('T').first;
    }
    if (reason != null) query['reason'] = reason;
    final res = await _get('/api/consumption-log', query);
    final list = jsonDecode(res.body) as List;
    return list.map((e) => ConsumptionLogEntry.fromJson(e)).toList();
  }

  Future<void> markStockOpened(int id,{StockItem? expected}) async {
    final today = DateTime.now().toIso8601String().split('T').first;
    await _patch('/api/stock/$id', {'opened_at': today},_intent(expected));
  }

  /// The stock CSV export is downloaded by opening this URL directly
  /// (server sets Content-Disposition) rather than fetched and saved here --
  /// no cross-platform file-save API is otherwise in this app's dependencies.
  /// Unlike the relative URIs [_uri] returns for plain http calls (which
  /// `package:http` resolves against the page location on web), url_launcher
  /// requires an absolute URI with a scheme, so resolve against Uri.base
  /// when there's no explicit server URL configured.
  Uri exportStockCsvUrl() {
    final uri = _uri('/api/stock/export.csv');
    return uri.hasScheme ? uri : Uri.base.resolveUri(uri);
  }

  /// Same approach as [exportStockCsvUrl] -- downloaded by opening the URL
  /// directly rather than fetched here.
  Uri exportConsumptionLogCsvUrl() {
    final uri = _uri('/api/consumption-log/export.csv');
    return uri.hasScheme ? uri : Uri.base.resolveUri(uri);
  }

  /// Sends the raw CSV text as the request body -- matches how the backend
  /// reads it (no multipart parsing needed there) and is the simplest thing
  /// for `package:http` to send after reading a picked file as a string.
  Future<StockImportResult> importStockCsv(String csv) async {
    final res = await _request(
      () => _transport
          .post(
            _uri('/api/stock/import.csv'),
            headers: {'content-type': 'text/csv'},
            body: csv,
          )
          .timeout(_uploadTimeout),
    );
    return StockImportResult.fromJson(jsonDecode(res.body));
  }

  Future<AppSettingsData> getSettings() async {
    final res = await _get('/api/settings');
    return AppSettingsData.fromJson(jsonDecode(res.body));
  }

  /// A real PATCH: omitted fields are left alone by the backend, so callers
  /// can change one setting without knowing the others.
  Future<AppSettingsData> updateSettings({
    int? expiringSoonDays,
    String? currency,
  }) async {
    final res = await _patch('/api/settings', {
      'expiring_soon_days': ?expiringSoonDays,
      'currency': ?currency,
    });
    return AppSettingsData.fromJson(jsonDecode(res.body));
  }

  Future<List<ShoppingListItem>> listShoppingList() async {
    final res = await _get('/api/shopping-list');
    final list = jsonDecode(res.body) as List;
    return list.map((e) => ShoppingListItem.fromJson(e)).toList();
  }

  Future<ShoppingListItem> createShoppingListItem({
    String? productUuid, int? productRevision,
    int? productId,
    String? name,
    double? amount,
    String? unit,
    int? categoryId,
    String? categoryUuid,
  }) async {
    final payload = <String, dynamic>{
      'product_id': ?productId,
      'product_uuid': ?productUuid, 'product_revision': ?productRevision,
      'name': ?name,
      'amount': ?amount,
      'unit': ?unit,
      'category_id': ?categoryId,
      'category_uuid': ?categoryUuid,
    };
    final res = await _post('/api/shopping-list', payload,_references(payload));
    return ShoppingListItem.fromJson(jsonDecode(res.body));
  }

  Future<ShoppingListItem> updateShoppingListItem(
    int id,
    Map<String, dynamic> payload,{ShoppingListItem? expected}) async {
    final res = await _patch('/api/shopping-list/$id', payload,_references(payload,_intent(expected)));
    return ShoppingListItem.fromJson(jsonDecode(res.body));
  }

  Future<void> deleteShoppingListItem(int id,{ShoppingListItem? expected}) async {
    await _delete('/api/shopping-list/$id',_intent(expected));
  }

  /// Returns how many done items were removed.
  Future<int> clearDoneShoppingListItems({List<ShoppingListItem>? expected}) async {
    if(expected==null)throw StateError('Shopping snapshot required');
    final objects={for(final item in expected) 'shopping:${item.id}':[item.itemUuid,item.revision]};
    final res = await _delete('/api/shopping-list/done',{'X-Vorrat-Objects':jsonEncode(objects)});
    return (jsonDecode(res.body) as Map<String, dynamic>)['deleted'] as int;
  }

  /// Queues one item per currently low-stock product that isn't already on
  /// the (open) list -- returns whatever was actually created, which may be
  /// empty if everything low-stock is already queued.
  Future<List<ShoppingListItem>> addLowStockToShoppingList() async {
    final res = await _post('/api/shopping-list/add-low-stock');
    final list = jsonDecode(res.body) as List;
    return list.map((e) => ShoppingListItem.fromJson(e)).toList();
  }

  Future<BarcodeLookupResult> lookupBarcode(String code) async {
    var lookupCode=code;
    List<Map<String,dynamic>> candidates=[];
    String? lot;
    if(isGs1Code(code)) {
      final parsed=jsonDecode((await _post('/api/barcode/interpret',{'code':code})).body) as Map<String,dynamic>;
      lookupCode=parsed['barcode'] as String;
      candidates=(parsed['candidates'] as List).cast<Map<String,dynamic>>();
      lot=parsed['lot'] as String?;
    }
    // Deliberately bypasses [_get]: a 404 here is a genuine "no such
    // barcode" answer to act on, not a failure to throw for. Every other
    // non-2xx still becomes an [ApiException] via [_checked] below.
    final res = await _request(
      () => _transport
          .get(_uri('/api/barcode/${Uri.encodeComponent(lookupCode)}'))
          .timeout(_timeout),
      allowNotFound: true,
    );
    if (res.statusCode == 404) {
      return BarcodeLookupResult(source: 'none', dateCandidates:candidates,canonicalBarcode:lookupCode,lot:lot);
    }
    _check(res);
    final body = jsonDecode(res.body) as Map<String, dynamic>;
    final source = body['source'] as String;
    if (source == 'local') {
      return BarcodeLookupResult(
        source: source,
        localProduct: Product.fromJson(body['product']),
        dateCandidates:candidates,canonicalBarcode:lookupCode,lot:lot,
      );
    }
    return BarcodeLookupResult(
      source: source,
      prefill: ProductPrefill.fromJson(body['product']),
      dateCandidates:candidates,canonicalBarcode:lookupCode,lot:lot,
    );
  }

  Future<Map<String,dynamic>> ocrDraft(List<int> bytes,String filename,String draft) async {
    final owner=currentUser?['account_id'];
    final identity=identityVersion;
    final transition=_identityTransition;
    // Native camera/gallery resume can finish while session verification is
    // still in flight. Wait for that check, never bypass it or adopt a new user.
    if(transition!=null){await transition.future.timeout(_timeout);}
    if(owner==null || owner!=currentUser?['account_id'] || identity!=identityVersion ||
        !sessionChecked || _identityBusy){throw StaleSessionResponse();}
    final request=http.MultipartRequest('POST',_uri('/api/ocr/expiry-label'))
      ..headers.addAll({'X-Vorrat-Account':'$owner','X-Vorrat-Draft':draft})
      ..files.add(http.MultipartFile.fromBytes('file',bytes,filename:filename,
        contentType:uploadImageType(bytes)));
    return jsonDecode((await _multipart(request,timeout:const Duration(seconds:30))).body) as Map<String,dynamic>;
  }
  Future<Map<String,dynamic>> ocrPhoto(int id,String photo,String batchUuid) async => jsonDecode((await _request(() => _transport.post(
    _uri('/api/stock/$id/photos/$photo/ocr'),headers:{'X-Vorrat-Batch':batchUuid}).timeout(const Duration(seconds:20)))).body) as Map<String,dynamic>;
  Future<void> confirmExpiry(int id,String batchUuid,{required String? previousDate,required String previousKind,
    required String date,required String kind,required String source,Map<String,dynamic>? updates,int? revision}) async {
    await _request(() => _transport.patch(_uri('/api/stock/$id/expiry-confirmation'),headers:{'X-Vorrat-Batch':batchUuid,..._references(updates ?? {},{'X-Vorrat-Objects':jsonEncode({'stock:$id':[batchUuid,revision]})}),'content-type':'application/json'},
      body:jsonEncode({'batch_uuid':batchUuid,'previous_date':previousDate,'previous_kind':previousKind,'date':date,'date_kind':kind,'source':source,'confirmed':true,'updates':?updates})).timeout(_timeout));
  }
  Future<Map<String,dynamic>> notificationPreferences() async => jsonDecode((await _get('/api/auth/notification-preferences')).body) as Map<String,dynamic>;
  Future<void> saveNotificationPreferences(Map<String,bool> changes) async {
    final owner=currentUser?['account_id'];
    if(owner==null || _identityBusy) throw StaleSessionResponse();
    await _request(() => _transport.patch(_uri('/api/auth/notification-preferences'),headers:{'X-Vorrat-Account':'$owner','content-type':'application/json'},body:jsonEncode(changes)).timeout(_timeout));
  }
  Future<Map<String,dynamic>> notificationEvents({int? after}) async => jsonDecode((await _get('/api/notification-events',{'after': ?after?.toString()})).body) as Map<String,dynamic>;
  Future<void> acknowledgeNotification(String event) async { await _post('/api/notification-events/$event/ack'); }
  Future<void> setHouseholdNotifications(bool enabled) async { await _patch('/api/settings',{'notifications_enabled':enabled}); }
}

class _PhotoUploadRequest extends http.MultipartRequest {
  final void Function(double)? progress;
  _PhotoUploadRequest(super.method, super.url, this.progress);
  @override
  http.ByteStream finalize() {
    final data = super.finalize();
    var sent = 0;
    return http.ByteStream(data.map((chunk) {
      sent += chunk.length;
      progress?.call(sent / contentLength);
      return chunk;
    }));
  }
}
