import 'package:flutter_test/flutter_test.dart';
import 'package:vorrat/util/numeric_input.dart';
import 'package:vorrat/state/stock_provider.dart';
void main(){
 for(final text in ['1,5','1.5',' 1,5 ','+1.5']){
  test('decimal comma/point $text',()=>expect(parseDecimalInput(text),1.5));
 }
 for(final text in ['', ' ', 'NaN','Infinity','-Infinity','1,234','1.234','1,234.5','1.234,5','1 234','1,2,3','1.2.3','1,','bad','1e309']){
  test('reject malformed or nonfinite $text',()=>expect(parseDecimalInput(text),isNull));
 }
 test('full editable precision survives',(){
  for(final value in [1.23456789012345,0.00000001,1.0,1.234,0.125,999999.123456]){
   expect(parseDecimalInput(editableNumber(value)),value);
  }
 });
 test('low-stock equality tolerates binary decimal summation without rounding quantities',(){
  ProductGroup group(double amount)=>ProductGroup(productId:1,productName:'Synthetic',totalAmount:amount,status:'ok',locationNames:{},lowStockThreshold:0.3);
  expect(group(0.1+0.2).isLowStock,isTrue);expect(group(0.300001).isLowStock,isFalse);
 });
}
