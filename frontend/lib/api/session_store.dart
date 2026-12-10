/// Only Android/iOS implementations may persist a credential. Browser storage
/// contains a non-secret pending-logout intent; cookies remain HttpOnly.
abstract class SessionStore {
  Future<String?> read(String origin);
  Future<void> write(String origin, String? value);
}

class MemorySessionStore implements SessionStore {
  String? value;
  @override
  Future<String?> read(String origin) async => value;
  @override
  Future<void> write(String origin, String? value) async {
    this.value = value;
  }
}
