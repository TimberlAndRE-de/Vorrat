import 'dart:convert';
import 'package:shared_preferences/shared_preferences.dart';
import 'session_store.dart';

SessionStore createSessionStore() => BrowserSessionStore();

class BrowserSessionStore implements SessionStore {
  static const key = 'vorrat_pending_logout';
  @override
  Future<String?> read() async =>
      (await SharedPreferences.getInstance()).getString(key);
  @override
  Future<void> write(String? value) async {
    final prefs = await SharedPreferences.getInstance();
    if (value == null) {
      await prefs.remove(key);
      return;
    }
    final data = jsonDecode(value) as Map<String, dynamic>;
    // Never persist a cookie, token, password, CSRF or cached user on web.
    if (data['logout'] == true) {
      await prefs.setString(
        key,
        jsonEncode({'origin': data['origin'], 'logout': true, 'all': data['all'] == true}),
      );
    } else {
      await prefs.remove(key);
    }
  }
}
