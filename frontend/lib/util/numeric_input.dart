import '../l10n/app_localizations.dart';

// A single comma or point is a decimal separator, never a grouping mark.
// Mixed/repeated separators, ambiguous three-digit groups, embedded whitespace
// and nonfinite values fail. Append a trailing fractional zero to disambiguate.
bool ambiguousNumber(String text)=>RegExp(r'^[+-]?[1-9][0-9]{0,2}[.,][0-9]{3}$').hasMatch(text.trim());
double? parseDecimalInput(String text) {
  final value=text.trim();
  if(ambiguousNumber(value) || value.length>64 || !RegExp(r'^[+-]?(?:[0-9]+(?:[.,][0-9]+)?|[.,][0-9]+)(?:[eE][+-]?[0-9]+)?$').hasMatch(value))return null;
  final number=double.tryParse(value.replaceAll(',','.'));
  return number!=null && number.isFinite && number.abs()<=1e12 ? number:null;
}
String editableNumber(double value){
  final text=value==value.roundToDouble()?value.toStringAsFixed(0):value.toString();
  return ambiguousNumber(text)?'${text}0':text;
}
String? decimalInputError(String text,AppLocalizations l10n,{bool optional=false,bool allowZero=false,double? maximum}) {
  if(optional && text.trim().isEmpty)return null;
  if(ambiguousNumber(text))return l10n.numberAmbiguous;
  final number=parseDecimalInput(text);
  return number==null || (allowZero?number<0:number<=0) || (maximum!=null && number>maximum)?l10n.numberInvalid:null;
}
int? parseWholeInput(String text)=>int.tryParse(text.trim());
String? wholeInputError(String text,AppLocalizations l10n,{bool optional=false,bool allowZero=false,int maximum=36500}) {
  if(optional && text.trim().isEmpty)return null;
  final number=parseWholeInput(text);
  return number==null || (allowZero?number<0:number<=0) || number>maximum?l10n.numberInvalid:null;
}
