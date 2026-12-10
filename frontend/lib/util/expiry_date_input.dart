/// Compact abbreviations always mean years 2000–2099; full years remain exact.
class ExpiryDateParse {
  final DateTime? date;
  final bool ambiguous;
  const ExpiryDateParse(this.date, {this.ambiguous = false});
}

ExpiryDateParse parseExpiryDate(String input) {
  final text = input.trim();
  final dates = <String, DateTime>{};
  void candidate(int year, int month, int day) {
    if (year < 1 ||
        year > 9999 ||
        month < 1 ||
        month > 12 ||
        day < 1 ||
        day > 31) {
      return;
    }
    final date = DateTime(year, month, day);
    if (date.year == year && date.month == month && date.day == day) {
      dates['$year-$month-$day'] = date;
    }
  }

  final iso = RegExp(r'^(\d{4})-(\d{2})-(\d{2})$').firstMatch(text);
  final dotted = RegExp(
    r'^(\d{1,2})\.(\d{1,2})\.(\d{2}|\d{4})$',
  ).firstMatch(text);
  int n(String value) => int.parse(value);
  if (iso != null) {
    candidate(n(iso[1]!), n(iso[2]!), n(iso[3]!));
  } else if (dotted != null) {
    candidate(
      n(dotted[3]!) + (dotted[3]!.length == 2 ? 2000 : 0),
      n(dotted[2]!),
      n(dotted[1]!),
    );
  } else if (RegExp(r'^\d{8}$').hasMatch(text)) {
    candidate(
      n(text.substring(0, 4)),
      n(text.substring(4, 6)),
      n(text.substring(6)),
    );
    candidate(
      n(text.substring(4)),
      n(text.substring(2, 4)),
      n(text.substring(0, 2)),
    );
  } else if (RegExp(r'^\d{6}$').hasMatch(text)) {
    candidate(
      2000 + n(text.substring(4)),
      n(text.substring(2, 4)),
      n(text.substring(0, 2)),
    );
  } else if (RegExp(r'^\d{5}$').hasMatch(text)) {
    candidate(
      2000 + n(text.substring(3)),
      n(text.substring(1, 3)),
      n(text.substring(0, 1)),
    );
    candidate(
      2000 + n(text.substring(3)),
      n(text.substring(2, 3)),
      n(text.substring(0, 2)),
    );
  }
  return ExpiryDateParse(
    dates.length == 1 ? dates.values.single : null,
    ambiguous: dates.length > 1,
  );
}

String displayExpiryDate(DateTime date) =>
    '${date.day.toString().padLeft(2, '0')}.${date.month.toString().padLeft(2, '0')}.${date.year.toString().padLeft(4, '0')}';
