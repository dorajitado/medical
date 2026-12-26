// RR-03: drafts survive query/component replacement while only explicit saves
// reach the versioned API. Every request uses the isolated synthetic workspace.
import { test, expect } from '@playwright/test';

test('candidate drafts survive optional context, menu changes and another candidate save', async ({page}) => {
  await page.goto('/');await expect(page.getByTestId('ct-review-headline')).toBeVisible();
  const refs=await page.locator('[data-proposal-ref]').evaluateAll(nodes=>nodes.slice(0,2).map(node=>node.getAttribute('data-proposal-ref')));
  const card=(index:number)=>page.locator(`[data-proposal-ref="${refs[index]}"]`);
  for(const index of [0,1]){
    await card(index).getByRole('button',{name:'측정·출처와 검토 기록',exact:true}).click();
    await card(index).getByRole('textbox',{name:'CT 후보 검토 메모'}).fill(`합성 저장 전 초안 ${index}`);
  }
  await page.getByRole('switch',{name:'병원 소견과도 대조하기 (선택)'}).check();
  await expect(page.getByTestId('ct-report-context')).toContainText('CT');
  await page.getByRole('button',{name:'CT 영상 열람',exact:true}).click();
  await page.getByRole('button',{name:'종합 검토',exact:true}).click();
  for(const index of [0,1]){
    await card(index).getByRole('button',{name:'측정·출처와 검토 기록',exact:true}).click();
    await expect(card(index).getByRole('textbox',{name:'CT 후보 검토 메모'})).toHaveValue(`합성 저장 전 초안 ${index}`);
    await expect(card(index).getByText('저장 전 초안',{exact:true})).toBeVisible();
  }
  await card(0).getByRole('button',{name:'후보 검토 기록 저장',exact:true}).click();
  await expect(card(0).getByText('저장 전 초안',{exact:true})).toHaveCount(0);
  // Wait for the replacement query, then open the other still-dirty record.
  await expect(card(1).getByRole('textbox',{name:'CT 후보 검토 메모'})).toHaveCount(0);
  await card(1).getByRole('button',{name:'측정·출처와 검토 기록',exact:true}).click();
  await expect(card(1).getByRole('textbox',{name:'CT 후보 검토 메모'})).toHaveValue('합성 저장 전 초안 1');
  await card(1).getByRole('button',{name:'저장 전 초안 버리기',exact:true}).click();
  await expect(card(1).getByRole('textbox',{name:'CT 후보 검토 메모'})).toHaveValue('');
  await expect(page.getByText('저장 전 초안',{exact:true})).toHaveCount(0);
});

test('new typing during a pending save survives its response and transient fetch failure', async ({page}) => {
  await page.goto('/');await expect(page.getByTestId('ct-review-headline')).toBeVisible();
  const ref=await page.locator('[data-proposal-ref]').first().getAttribute('data-proposal-ref');
  const card=page.locator(`[data-proposal-ref="${ref}"]`);
  await card.getByRole('button',{name:'측정·출처와 검토 기록',exact:true}).click();
  await card.getByRole('textbox',{name:'CT 후보 검토 메모'}).fill('합성 먼저 저장할 내용');
  let release!:()=>void;let arrived!:()=>void;
  const gate=new Promise<void>(resolve=>{release=resolve;});
  const sent=new Promise<void>(resolve=>{arrived=resolve;});
  await page.route('**/api/studies/*/reviews',async route=>{
    if(route.request().method()!=='POST'){await route.continue();return;}
    arrived();await gate;await route.continue();
  });
  await card.getByRole('button',{name:'후보 검토 기록 저장',exact:true}).click();await sent;
  await card.getByRole('textbox',{name:'CT 후보 검토 메모'}).fill('합성 응답 대기 중 추가 입력');release();
  await expect(card.getByRole('textbox',{name:'CT 후보 검토 메모'})).toHaveCount(0);
  await card.getByRole('button',{name:'측정·출처와 검토 기록',exact:true}).click();
  await expect(card.getByRole('textbox',{name:'CT 후보 검토 메모'})).toHaveValue('합성 응답 대기 중 추가 입력');
  await page.route('**/api/series/*/ct-review?*',route=>route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({detail:'합성 일시 조회 실패'})}));
  await page.getByRole('switch',{name:'병원 소견과도 대조하기 (선택)'}).click();
  await expect(page.getByText('합성 일시 조회 실패',{exact:true})).toBeVisible();
  await page.unroute('**/api/series/*/ct-review?*');await page.getByRole('button',{name:'재시도',exact:true}).click();
  await card.getByRole('button',{name:'측정·출처와 검토 기록',exact:true}).click();
  await expect(card.getByRole('textbox',{name:'CT 후보 검토 메모'})).toHaveValue('합성 응답 대기 중 추가 입력');
  await card.getByRole('button',{name:'저장 전 초안 버리기',exact:true}).click();
  await expect(card.getByRole('textbox',{name:'CT 후보 검토 메모'})).toHaveValue('합성 먼저 저장할 내용');
});
