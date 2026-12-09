/// Only Android/iOS implementations may persist a credential. Browser storage
/// contains a non-secret pending-logout intent; cookies remain HttpOnly.
abstract class SessionStore {
  Future<String?> read();
  Future<void> write(String? value);
}

class MemorySessionStore implements SessionStore {
  String? value;
  @override
  Future<String?> read() async => value;
  @override
  Future<void> write(String? value) async {
    this.value = value;
  }
}
