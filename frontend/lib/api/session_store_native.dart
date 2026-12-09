import 'dart:io';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'session_store.dart';

SessionStore createSessionStore() => Platform.isAndroid || Platform.isIOS
    ? NativeSessionStore()
    : MemorySessionStore();

class NativeSessionStore implements SessionStore {
  static const key = 'vorrat_session_v1';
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
  Future<String?> read() => storage.read(key: key);
  @override
  Future<void> write(String? value) => value == null
      ? storage.delete(key: key)
      : storage.write(key: key, value: value);
}
