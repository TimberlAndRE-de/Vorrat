import 'dart:convert';
import 'package:shared_preferences/shared_preferences.dart';
import 'session_store.dart';

SessionStore createSessionStore() => BrowserSessionStore();

class BrowserSessionStore implements SessionStore {
  String key(String origin) =>
      'vorrat_pending_logout:${base64Url.encode(utf8.encode(origin))}';
  @override
  Future<String?> read(String origin) async =>
      (await SharedPreferences.getInstance()).getString(key(origin));
  @override
  Future<void> write(String origin, String? value) async {
    final prefs = await SharedPreferences.getInstance();
    if (value == null) {
      await prefs.remove(key(origin));
      return;
    }
    final data = jsonDecode(value) as Map<String, dynamic>;
    // Never persist a cookie, token, password, CSRF or cached user on web.
    if (data['logout'] == true) {
      await prefs.setString(
        key(origin),
        jsonEncode({
          'origin': data['origin'],
          'logout': true,
          'all': data['all'] == true,
        }),
      );
    } else {
      await prefs.remove(key(origin));
    }
  }
}
