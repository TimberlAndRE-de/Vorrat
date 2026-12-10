import 'dart:js_interop';

@JS('window.addEventListener')
external void _listen(JSString type, JSFunction listener);
extension type _Unload(JSObject _) implements JSObject {
  external void preventDefault();
  external set returnValue(JSString value);
}
final _guards = <Object, bool Function()>{};
bool _listening = false;
void registerUnsaved(Object owner, bool Function() dirty) {
  _guards[owner] = dirty;
  if (_listening) return;
  _listening = true;
  _listen(
    'beforeunload'.toJS,
    ((JSObject raw) {
      if (_guards.values.any((dirty) => dirty())) {
        final event = _Unload(raw);
        event.preventDefault();
        event.returnValue = ''.toJS;
      }
    }).toJS,
  );
}

void unregisterUnsaved(Object owner) {
  _guards.remove(owner);
}
