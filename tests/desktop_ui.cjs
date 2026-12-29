const assert=require('node:assert/strict');
const {chromium}=require('playwright-core');
(async()=>{
 const browser=await chromium.launch({executablePath:'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true});
 const page=await browser.newPage({viewport:{width:1100,height:1100}});const calls=[];
 await page.route('**/api',async route=>{const d=route.request().postDataJSON();calls.push(d);
 let result={ok:true};if(['connect','status'].includes(d.action))result={connected:true,usb:true,bluetooth:true,paused:false,fault:false,local_usb:false};
 if(d.action==='tap')await new Promise(r=>setTimeout(r,100));
 await route.fulfill({json:result});});
 await page.goto('http://127.0.0.1:8767/');
 assert(await page.locator('#activate').isDisabled());
 await page.locator('#connect').click();await page.waitForFunction(()=>document.getElementById('state').textContent==='Ready');
 await page.locator('#activate').click();await page.keyboard.press('a');await page.keyboard.press('Escape');await page.waitForTimeout(100);
 assert(calls.some(d=>d.action==='key'&&d.key===4&&d.down));assert(calls.some(d=>d.action==='release'));
 await page.locator('#pasteValue').fill('ExampleOnly!9');assert.equal(await page.locator('#pasteValue').evaluate(e=>getComputedStyle(e).webkitTextSecurity),'disc');
 await page.locator('#send').click();await page.waitForTimeout(100);assert.equal(await page.locator('#pasteValue').inputValue(),'');
 assert(calls.some(d=>d.action==='text'&&d.text==='ExampleOnly!9'&&!d.multiline));
 // Password/newline content must reach validation unchanged, never be stripped by an input field.
 await page.evaluate(()=>window.receiveClipboard('ExampleOnly!9\n'));
 assert.equal(await page.locator('#pasteValue').inputValue(),'ExampleOnly!9\n');
 await page.locator('#send').click();await page.waitForTimeout(100);
 assert(calls.some(d=>d.action==='text'&&d.text==='ExampleOnly!9\n'&&!d.multiline));
 await page.getByRole('button',{name:'Shift',exact:true}).click();await page.getByRole('button',{name:'q',exact:true}).click();
 await page.getByRole('button',{name:'w',exact:true}).click();await page.locator('#stop').click();await page.waitForTimeout(250);
 assert(calls.some(d=>d.chord==='shift+q'));assert(!calls.some(d=>d.chord==='shift+w'));
 await page.screenshot({path:'dist/desktop-verified.png',fullPage:true});
 await browser.close();console.log('PASS desktop capture, Esc/release, masked paste/clear, on-screen chords, Stop cancels queued keys');
})().catch(e=>{console.error(e);process.exit(1)});
