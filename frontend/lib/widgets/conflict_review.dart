import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../api/client.dart';
import '../l10n/app_localizations.dart';

/// Review is a read. Only an explicit confirmation adopts a new precondition;
/// editable controllers are untouched and no mutation is retried.
Future<T?> reviewConflict<T>(BuildContext context,Object error,Future<T?> Function() load,bool Function(T) sameLifetime,String Function(T) describe) async {
  if(error is! ApiException || error.statusCode!=409 || !error.body.contains('object_revision_changed'))return null;
  final api=context.read<ApiClient>();
  final identity=api.identityVersion;
  try {
    final current=await load();
    if(!context.mounted || identity!=api.identityVersion || current==null || !sameLifetime(current))return null;
    final l10n=AppLocalizations.of(context)!;
    final accept=await showDialog<bool>(context:context,builder:(context)=>AlertDialog(
      title:Text(l10n.reviewCurrentValues),
      content:SingleChildScrollView(child:Text('${l10n.objectConflict}\n\n${describe(current)}')),
      actions:[TextButton(onPressed:()=>Navigator.pop(context,false),child:Text(l10n.cancelButton)),
        TextButton(onPressed:()=>Navigator.pop(context,true),child:Text(l10n.keepEditableInput))]));
    if(accept==true && context.mounted && identity==api.identityVersion)return current;
  } catch (_) { /* Keep the original assertion and all editable input. */ }
  return null;
}
