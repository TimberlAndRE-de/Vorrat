import 'package:flutter_test/flutter_test.dart';
import 'package:vorrat/navigation.dart';

void main() {
  for (final path in [
    '/stock',
    '/shopping',
    '/settings',
    '/products/12',
    '/products/12/edit',
    '/stock/new',
    '/scan/history',
    '/settings/tokens',
    '/batches/2/01234567-0123-0123-0123-012345678901/photos',
  ]) {
    test(
      'meaningful route is restorable $path',
      () => expect(AppNavigation.safePath(Uri.parse(path)), path),
    );
  }
  for (final path in [
    '/api/auth/users',
    '/products/0',
    '/products/-1',
    '/batches/1/recycled/photos',
    '//evil.invalid/anything',
  ]) {
    test(
      'unsupported route is controlled $path',
      () => expect(AppNavigation.safePath(Uri.parse(path)), '/stock'),
    );
  }
  test('URI canonicalization keeps read-only page routes canonical', () {
    expect(AppNavigation.safePath(Uri.parse('/products/%31')), '/products/1');
    expect(
      AppNavigation.safePath(Uri.parse('/products/1/../../settings')),
      '/settings',
    );
  });
  test(
    'route state omits query credentials and private drafts',
    () => expect(
      AppNavigation.safePath(Uri.parse('/products/1?draft=private')),
      '/products/1',
    ),
  );
}
