"""Chromium drives the release Flutter web build over HTTPS against real APIs.

External OFF metadata/image availability is fixture-only. Error injection uses
browser network interruption, a part MIME mismatch and a Tesseract timeout shim.
No application test bypass is compiled in.
"""
from email.parser import BytesParser
from email.policy import default
import hashlib
import json
import os
from pathlib import Path
import re
import time
from playwright.sync_api import sync_playwright, expect

BASE='https://browser:8099'
ROOT=Path('/evidence')
passed=[]
uploads=[]


def check(name):
    passed.append(name)
    print('PASS',name,flush=True)


def main():
    with sync_playwright() as playwright:
        browser=playwright.chromium.launch(args=['--no-sandbox','--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream'])
        context=browser.new_context(ignore_https_errors=True,locale='en-GB',viewport={'width':1200,'height':1000})
        context.add_init_script("localStorage.setItem('flutter.scan_enabled','true')")
        page=context.new_page();page.set_default_timeout(30000)
        errors=[]
        page.on('pageerror',lambda error:errors.append(str(error)))
        def record(request):
            if request.method=='POST' and ('/api/ocr/expiry-label' in request.url or re.search(r'/api/stock/\d+/photos$',request.url)):
                content=request.post_data_buffer or b''
                envelope=BytesParser(policy=default).parsebytes(b'Content-Type: '+request.headers.get('content-type','').encode()+b'\r\nMIME-Version: 1.0\r\n\r\n'+content)
                part=next((part for part in envelope.walk() if part.get_param('name',header='content-disposition')=='file'),None)
                uploads.append({'path':request.url.split(BASE)[-1],'multipart':request.headers.get('content-type','').startswith('multipart/form-data; boundary='),'part_mime':part.get_content_type() if part else None,'image_sha256':hashlib.sha256(part.get_payload(decode=True)).hexdigest() if part else None,'csrf_present':bool(request.headers.get('x-csrf-token'))})
        page.on('request',record)
        def text(value):return page.get_by_text(value,exact=True).or_(page.get_by_label(value,exact=False)).first
        def button(value):return page.get_by_role('button',name=value,exact=True)
        def enter(locator,value):
            # Flutter has semantic proxy inputs and a separate active editor.
            # Focus first, then type real keyboard events after it is connected.
            page.wait_for_timeout(350);locator.click();page.wait_for_timeout(200)
            page.keyboard.press('ControlOrMeta+A');page.keyboard.type(value,delay=15)
            page.wait_for_timeout(100)
            expect(locator).to_have_value(value)

        def activate():
            page.wait_for_function("document.querySelector('flt-semantics') || document.querySelector('flt-semantics-placeholder')")
            placeholder=page.locator('flt-semantics-placeholder')
            if placeholder.count():placeholder.dispatch_event('click')
            page.locator('flt-semantics').first.wait_for(state='attached')
        def screenshot(name):page.screenshot(path=str(ROOT/(name+'.png')),full_page=False)
        def upload(image,name=None,source='Choose photo from gallery'):
            with page.expect_file_chooser() as picker:button(source).click()
            with page.expect_response('**/api/ocr/expiry-label',timeout=45000) as response:
                picker.value.set_files({'name':name or image,'mimeType':'application/octet-stream','buffer':(ROOT/image).read_bytes()})
            return response.value
        def review(date='31027',capture=False):
            text('Review date candidates').wait_for()
            field=page.get_by_role('textbox',name=re.compile('Expiry date'))
            enter(field,date)
            page.get_by_text('03.10.2027',exact=True).wait_for()
            if capture:
                screenshot('ocr-success-desktop')
                page.set_viewport_size({'width':390,'height':844});page.wait_for_timeout(500);screenshot('ocr-success-mobile');page.set_viewport_size({'width':1200,'height':1000})
            button('Confirm this date').click()
            text('Review date candidates').wait_for(state='hidden')
        try:
            for _ in range(60):
                try:
                    if context.request.get(BASE+'/api/health').ok:break
                except Exception:time.sleep(.5)
            else:raise AssertionError('synthetic HTTPS backend did not become ready')
            with page.expect_response('**/api/auth/session'):page.goto(BASE,wait_until='domcontentloaded')
            activate();page.locator('input').nth(2).wait_for(state='attached')
            page.get_by_role('textbox',name='Username',exact=True).click()
            page.wait_for_timeout(200);page.keyboard.type('browser-admin',delay=15)
            page.get_by_label('Password',exact=True).click()
            page.wait_for_timeout(200);page.keyboard.type(os.environ['BROWSER_TEST_PASSWORD'],delay=15)
            page.wait_for_timeout(150)
            with page.expect_response('**/api/auth/login') as login:button('Sign in').click()
            assert login.value.status==200, {'status':login.value.status,'username_length':len(login.value.request.post_data_json.get('username','')),'password_length':len(login.value.request.post_data_json.get('password',''))}
            csrf=login.value.json()['csrf_token']
            button('View').wait_for()
            cookies=context.cookies();assert any(c['name']=='__Host-vorrat_session' and c['secure'] and c['httpOnly'] for c in cookies)
            check('actual Flutter login and Secure HttpOnly session over HTTPS')
            button('View').click();text('Grouped by product').click()
            page.get_by_text(re.compile('Synthetic oats')).first.wait_for();screenshot('grouped-desktop')
            page.set_viewport_size({'width':390,'height':844});page.wait_for_timeout(200);screenshot('grouped-mobile');page.set_viewport_size({'width':1200,'height':1000})
            check('grouped inventory renders authenticated master thumbnail')
            page.get_by_role('button',name=re.compile('Synthetic oats')).first.click();page.wait_for_url('**/#/products/1')
            product_url=page.url;check('product navigation creates browser history')
            page.go_back();page.wait_for_url('**/#/stock');page.go_forward();page.wait_for_url(product_url)
            page.reload(wait_until='domcontentloaded');activate();page.get_by_text(re.compile('Synthetic oats')).first.wait_for()
            assert page.url==product_url;check('Back Forward refresh preserve authenticated product link')
            page.goto(BASE+'/#/scan',wait_until='domcontentloaded');activate()
            for first in [True,False]:
                button('Enter barcode manually').click()
                enter(page.get_by_role('textbox').last,'9780201379624')
                with page.expect_response('**/api/barcode/9780201379624') as lookup:button('Look up').click()
                assert lookup.value.status==200
                assert lookup.value.json()['source']==('off' if first else 'local')
                enter(page.get_by_role('textbox',name=re.compile('Expiry date')),'31027')
                page.get_by_text('03.10.2027',exact=True).wait_for()
                with page.expect_response(lambda r:r.url==BASE+'/api/stock' and r.request.method=='POST') as stock_response:
                    button('Save' if first else 'Add').click()
                assert stock_response.value.status==201
                button('Enter barcode manually').wait_for()
            products=context.request.get(BASE+'/api/products').json()
            off=next(p for p in products if p['barcode']=='9780201379624')
            batches=context.request.get(BASE+f"/api/stock?product_id={off['id']}").json()
            assert len(batches)==2 and all(b['best_before_date']=='2027-10-03' for b in batches), [{'id':b['id'],'date':b['best_before_date']} for b in batches]
            assert off['image_url'].startswith('/uploads/') and context.request.get(BASE+off['image_url']).ok
            check('new OFF-fixture product with master image and repeated barcode adds two real batches')
            page.goto(BASE+'/#/stock/new',wait_until='domcontentloaded');activate()
            name=page.get_by_role('textbox',name='Name',exact=True)
            enter(name,'Synthetic browser product')
            field=page.get_by_role('textbox',name=re.compile('Expiry date'))
            enter(field,'31027');page.get_by_text('03.10.2027',exact=True).wait_for()
            screenshot('fast-date-desktop');check('compact manual expiry displays interpreted date without submitting')
            for image,filename,source,mime in [('label.png','label.png','Choose photo from gallery','image/png'),('label.jpg','renamed.png','Choose photo from gallery','image/jpeg'),('label.jpg','camera-capture','Read expiry label (OCR)','image/jpeg')]:
                response=upload(image,filename,source)
                assert response.status==200,response.text()
                last=uploads[-1]
                assert last['multipart'] and last['part_mime']==mime and last['csrf_present'],last
                assert last['image_sha256']==hashlib.sha256((ROOT/image).read_bytes()).hexdigest()
                text('Review date candidates').wait_for()
                review(capture=filename=='label.png');check('real '+source+' '+filename+' bytes MIME and explicit manual confirmation')
            # Inactive/resumed browser events exercise the deployed lifecycle observer.
            page.evaluate("Object.defineProperty(document,'visibilityState',{configurable:true,get:()=> 'hidden'});document.dispatchEvent(new Event('visibilitychange'))")
            page.evaluate("Object.defineProperty(document,'visibilityState',{configurable:true,get:()=> 'visible'});document.dispatchEvent(new Event('visibilitychange'))")
            page.wait_for_timeout(1000)
            name.click();expect(name).to_have_value('Synthetic browser product')
            check('same-account lifecycle revalidation preserves draft input')
            # The frontend rejects unsupported signatures locally and retains input.
            with page.expect_file_chooser() as picker:button('Choose photo from gallery').click()
            picker.value.set_files(str(ROOT/'unsupported.heic'))
            text('Unsupported or invalid image. Use JPEG, PNG or WebP; convert HEIC/HEIF first.').wait_for()
            name.click();expect(name).to_have_value('Synthetic browser product');screenshot('ocr-error-desktop')
            page.set_viewport_size({'width':390,'height':844});text('Unsupported or invalid image. Use JPEG, PNG or WebP; convert HEIC/HEIF first.').scroll_into_view_if_needed();screenshot('ocr-error-mobile');page.set_viewport_size({'width':1200,'height':1000})
            check('unsupported HEIC signature has visible localized fallback')
            # A real backend 415: alter only the part MIME on a supported JPEG.
            def mismatch(route):
                route.continue_(post_data=route.request.post_data_buffer.replace(b'image/jpeg',b'image/png'))
            page.route('**/api/ocr/expiry-label',mismatch,times=1)
            response=upload('label.jpg');assert response.status==415
            text('Unsupported or invalid image. Use JPEG, PNG or WebP; convert HEIC/HEIF first.').wait_for()
            check('real backend MIME rejection HTTP 415 remains recoverable')
            response=upload('blank.png');assert response.status==200
            text('No reliable date found. Enter the date manually or cancel.').wait_for();review()
            check('real no-date OCR result allows manual confirmation')
            (ROOT/'ocr-mode').write_text('timeout')
            response=upload('label.png');assert response.status==408,response.text()
            (ROOT/'ocr-mode').write_text('normal')
            text('Recognition unavailable or failed. Retry or use the manual date picker.').wait_for()
            name.click();expect(name).to_have_value('Synthetic browser product');check('real bounded OCR worker timeout keeps form and retry')
            page.route('**/api/ocr/expiry-label',lambda route:route.abort('internetdisconnected'),times=1)
            with page.expect_file_chooser() as picker:button('Choose photo from gallery').click()
            picker.value.set_files(str(ROOT/'label.png'))
            text('Recognition unavailable or failed. Retry or use the manual date picker.').wait_for()
            name.click();expect(name).to_have_value('Synthetic browser product');check('browser network interruption keeps manual form')
            with page.expect_file_chooser() as picker:button('Choose photo from gallery').click()
            picker.value.set_files([])
            page.wait_for_timeout(400)
            # Some browser file-picker implementations fire cancel rather than change.
            page.locator('input[type=file]').evaluate_all("els=>els.forEach(e=>e.dispatchEvent(new Event('cancel')))")
            page.wait_for_timeout(200)
            response=upload('label.png');assert response.status==200;review()
            check('file selection cancellation and subsequent retry')
            page.evaluate('history.back()')
            text('Discard unsaved changes?').wait_for();button('Keep editing').click()
            page.wait_for_timeout(200);assert page.url.endswith('/#/stock/new')
            name.click();expect(name).to_have_value('Synthetic browser product');check('browser Back protects unsaved input')
            checkbox=page.get_by_role('checkbox',name='Attach this photo to the saved batch',exact=True)
            checkbox.focus();checkbox.press('Space');expect(checkbox).to_be_checked()
            with page.expect_response(lambda r:r.url==BASE+'/api/stock' and r.request.method=='POST') as created:button('Save').click()
            assert created.value.status==201,created.value.text()
            batch=created.value.json()
            page.wait_for_url(re.compile(r'.*/#/batches/\d+/[a-f0-9-]+/photos'))
            check('optional OCR image opens explicit batch-exclusive attachment review')
            with page.expect_response(lambda r:bool(re.search(r'/api/stock/\d+/photos$',r.url)) and r.request.method=='POST') as attached:button('Attach to this batch').click()
            assert attached.value.status==201
            assert uploads[-1]['part_mime']=='image/png'
            check('ordinary batch upload uses real multipart bytes and explicit ownership')
            with page.expect_file_chooser() as picker:button('Choose photo from gallery').click()
            picker.value.set_files({'name':'ordinary-renamed.png','mimeType':'image/png','buffer':(ROOT/'label.jpg').read_bytes()})
            with page.expect_response(lambda r:bool(re.search(r'/api/stock/\d+/photos$',r.url)) and r.request.method=='POST') as ordinary:button('Attach to this batch').click()
            assert ordinary.value.status==201 and uploads[-1]['part_mime']=='image/jpeg'
            assert context.request.get(BASE+f"/api/stock/{batch['id']}/photos").json().__len__()==2
            assert context.request.get(BASE+'/api/stock/1/photos').json()==[]
            assert context.request.get(BASE+f"/api/products/{batch['product_id']}").json()['image_url'] is None
            check('ordinary gallery photo path remains batch-exclusive and separate from master imagery')
            screenshot('batch-photos-desktop')
            page.go_back();page.wait_for_timeout(400)
            # A subsequent root visit has no dirty form: successful save clears it.
            page.goto(BASE+'/#/stock',wait_until='domcontentloaded');activate();button('View').wait_for()
            button('View').click();text('Every batch').click();screenshot('individual-desktop')
            page.set_viewport_size({'width':390,'height':844});page.wait_for_timeout(300);screenshot('individual-mobile')
            button('Edit batch').first.click();text('Edit batch').wait_for()
            page.wait_for_url(re.compile(r'.*/#/batches/\d+/[a-f0-9-]+$'))
            edit_id=int(page.url.split('/#/batches/')[1].split('/')[0])
            current=next(row for row in context.request.get(BASE+'/api/stock').json() if row['id']==edit_id)
            field=page.get_by_role('textbox',name=re.compile('Expiry date'))
            enter(field,'031027');screenshot('fast-date-mobile')
            enter(page.get_by_role('textbox').first,'5.25')
            text('Synthetic shelf').click()
            race_headers={'Origin':BASE,'X-CSRF-Token':csrf,'X-Vorrat-Objects':json.dumps({f"stock:{edit_id}":[current['batch_uuid'],current['revision']]})}
            concurrent=context.request.patch(BASE+f'/api/stock/{edit_id}',headers=race_headers,data={'amount':current['amount']+1})
            assert concurrent.status==200,concurrent.text()
            with page.expect_response(lambda r:r.url==BASE+f'/api/stock/{edit_id}' and r.request.method=='PATCH') as stale:button('Save').click()
            assert stale.value.status==409
            text('Review current values').wait_for();button('Keep my input for review').click()
            unchanged=next(row for row in context.request.get(BASE+'/api/stock').json() if row['id']==edit_id)
            assert unchanged['amount']==current['amount']+1 and unchanged['best_before_date']==current['best_before_date']
            check('stale direct edit retains input and never automatically replays the mutation')
            with page.expect_response(lambda r:r.url==BASE+f'/api/stock/{edit_id}' and r.request.method=='PATCH') as saved:button('Save').click()
            assert saved.value.status==200 and saved.value.json()['amount']==5.25
            assert saved.value.json()['best_before_date']=='2027-10-03' and saved.value.json()['location_id']==1
            page.wait_for_timeout(400)
            check('ungrouped direct editor saves quantity date and captured destination after explicit review')
            button('Edit batch').first.click();text('Edit batch').wait_for()
            page.wait_for_url(re.compile(r'.*/#/batches/\d+/[a-f0-9-]+$'))
            enter(page.get_by_role('textbox').first,'999')
            button('Cancel').click();text('Discard unsaved changes?').wait_for();button('Discard changes').click()
            assert next(row for row in context.request.get(BASE+'/api/stock').json() if row['id']==edit_id)['amount']==5.25
            check('direct editor cancellation discards draft without writing stock')
            button('Batch photos').first.click();page.wait_for_url(re.compile(r'.*/#/batches/'))
            screenshot('batch-photos-mobile')
            check('ungrouped direct photo action participates in history')
            page.go_back();page.wait_for_timeout(250);page.go_forward();page.wait_for_timeout(250)
            assert '/photos' in page.url
            page.reload(wait_until='domcontentloaded');activate();text('Optional photos belong only to this batch. Up to 12 photos, 10 MiB each and 60 MiB per batch.').wait_for()
            check('batch photo deep link restores ownership after refresh')
            context.clear_cookies();page.reload(wait_until='domcontentloaded');activate();button('Sign in').wait_for()
            assert not text('Synthetic browser product').count()
            check('private routes remain gated after session loss')
            assert not errors,errors
            check('no uncaught browser page errors')
        except BaseException:
            screenshot('failure')
            print('FAIL URL',page.url,'visible',page.locator('body').inner_text()[:2500],flush=True)
            print('active semantics',page.locator('flt-semantics[aria-label]').evaluate_all("els=>els.map(e=>({role:e.getAttribute('role'),label:e.getAttribute('aria-label')}))")[:35],flush=True)
            raise
        finally:
            (ROOT/'ocr-mode').write_text('normal')
            (ROOT/'results.json').write_text(json.dumps({'passed':passed,'count':len(passed),'uploads':uploads,'physical_device_testing':False},indent=2))
            browser.close()


if __name__=='__main__':main()
