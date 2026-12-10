import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:vorrat/l10n/app_localizations.dart';
import 'package:vorrat/widgets/expiry_date_field.dart';

void main() {
  for (final language in ['de', 'en']) {
    testWidgets(
      'date text preserves invalid input and synchronizes external dates $language',
      (tester) async {
        final key = GlobalKey<ExpiryDateFieldState>();
        DateTime? selected;
        var edits = 0;
        Widget app(DateTime? date) => MaterialApp(
          locale: Locale(language),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(
            body: ExpiryDateField(
              key: key,
              value: date,
              onEdited: () => edits++,
              onChanged: (v) => selected = v,
            ),
          ),
        );
        await tester.pumpWidget(app(DateTime(1999, 12, 31)));
        await tester.pumpAndSettle();
        expect(key.currentState!.controller.text, '31.12.1999');
        await tester.enterText(find.byType(TextFormField), '31027');
        await tester.pump();
        expect(selected, DateTime(2027, 10, 3));
        expect(find.text('03.10.2027'), findsOneWidget);
        expect(edits, 1);
        await tester.enterText(find.byType(TextFormField), '31.02.2027');
        await tester.pump();
        expect(key.currentState!.validate(), isFalse);
        await tester.pump();
        expect(key.currentState!.controller.text, '31.02.2027');
        expect(selected, DateTime(2027, 10, 3));
        await tester.pumpWidget(app(DateTime(2000, 2, 29)));
        await tester.pump();
        expect(key.currentState!.controller.text, '29.02.2000');
        expect(key.currentState!.validate(), isTrue);
        await tester.tap(find.byIcon(Icons.clear));
        await tester.pump();
        expect(selected, isNull);
        expect(key.currentState!.controller.text, isEmpty);
        expect(key.currentState!.validate(), isTrue);
      },
    );
  }
}
