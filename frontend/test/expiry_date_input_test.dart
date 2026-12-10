import 'package:flutter_test/flutter_test.dart';
import 'package:vorrat/util/expiry_date_input.dart';

void main() {
  for (final text in [
    '20271003',
    '03102027',
    '031027',
    '31027',
    '3.10.27',
    '03.10.2027',
    '2027-10-03',
  ]) {
    test(
      'required compact date $text',
      () => expect(parseExpiryDate(text).date, DateTime(2027, 10, 3)),
    );
  }
  for (final text in [
    '',
    ' ',
    '0310',
    '310227',
    '20270229',
    '29.02.1900',
    '0.10.27',
    '03.13.27',
    '2027-02-31',
    '2027-1-2',
    'garbage',
    '000000',
    '20270003',
  ]) {
    test(
      'invalid/incomplete date $text',
      () => expect(parseExpiryDate(text).date, isNull),
    );
  }
  for (final text in ['11127', '10127', '20011201']) {
    test('ambiguous $text requires explicit separators', () {
      expect(parseExpiryDate(text).date, isNull);
      expect(parseExpiryDate(text).ambiguous, isTrue);
    });
  }
  test('full year and leap policy never clamps', () {
    expect(parseExpiryDate('29.02.2000').date, DateTime(2000, 2, 29));
    expect(parseExpiryDate('290200').date, DateTime(2000, 2, 29));
    expect(parseExpiryDate('0001-01-01').date, DateTime(1));
    expect(parseExpiryDate('31.12.9999').date, DateTime(9999, 12, 31));
    expect(parseExpiryDate('010199').date, DateTime(2099));
    expect(displayExpiryDate(DateTime(1)), '01.01.0001');
  });
}
