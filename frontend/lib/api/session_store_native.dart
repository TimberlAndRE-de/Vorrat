import 'dart:io';
import 'dart:convert';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'session_store.dart';

SessionStore createSessionStore() => Platform.isAndroid || Platform.isIOS
    ? NativeSessionStore()
    : MemorySessionStore();

class NativeSessionStore implements SessionStore {
  String key(String origin) =>
      'vorrat_session_v1:${base64Url.encode(utf8.encode(origin))}';
  final FlutterSecureStorage storage;
  NativeSessionStore({FlutterSecureStorage? storage})
    : storage =
          storage ??
          const FlutterSecureStorage(
            aOptions: AndroidOptions(),
            iOptions: IOSOptions(
              accessibility: KeychainAccessibility.first_unlock_this_device,
              synchronizable: false,
            ),
          );
  @override
  Future<String?> read(String origin) => storage.read(key: key(origin));
  @override
  Future<void> write(String origin, String? value) => value == null
      ? storage.delete(key: key(origin))
      : storage.write(key: key(origin), value: value);
}
