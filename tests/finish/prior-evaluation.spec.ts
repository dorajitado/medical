// Spatial/evaluation UI acceptance uses explicit synthetic images/reviewer
// inputs. It does not assess disease detection or expert-annotation accuracy.
import {test,expect} from '@playwright/test';
import {createHash} from 'node:crypto';
async function selectCurrent(page:any){
  await expect(page.getByRole('combobox',{name:'작업할 검사'})).toBeEnabled();
  await page.getByRole('combobox',{name:'작업할 검사'}).click();
  await page.getByRole('option').filter({hasText:'20260102'}).click();
}

test('actual prior CT intensities align before an explicit new comparison version',async({page})=>{
  await page.goto('/#prior');await selectCurrent(page);
  await expect(page.getByRole('heading',{name:'이전 CT 영상 정합 확인',exact:true})).toBeVisible();
  await expect(page.getByText('영상 정합 확인 후에만 변화 계산 가능',{exact:false})).toBeVisible();
  await expect(page.locator('canvas[aria-label="강체 정합을 적용한 이전 CT 단면"]')).toBeVisible();
  const values=await page.locator('canvas').evaluateAll(nodes=>nodes.map(node=>{
    const canvas=node as HTMLCanvasElement;return Array.from(canvas.getContext('2d')!.getImageData(0,0,canvas.width,canvas.height).data);
  }));
  expect(values[0]).toEqual(values[1]);
  await page.getByRole('button',{name:'이 단면을 정합 검토 목록에 추가',exact:true}).click();
  await page.getByRole('textbox',{name:'영상 정합 검토 근거'}).fill('합성 입력의 알려진 HU/강체 이동과 겹침 확인');
  await page.getByRole('checkbox',{name:'추가한 단면의 영상 겹침과 동일 병변 연결을 직접 확인했습니다'}).check();
  await page.getByRole('button',{name:'영상 정합 확인·변화 계산을 새 버전으로 저장',exact:true}).click();
  await expect(page.getByText('확인한 단면의 정합 검토 기록 있음',{exact:false})).toBeVisible();
  await expect(page.getByText(/차이 0\.00, 0\.0%/).first()).toBeVisible();
  await page.screenshot({path:'data/day-finish-browser/prior-aligned-1280.png'});
  await page.route('**/api/longitudinal/*/preview*',route=>route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({detail:'합성 정합 단면 오류'})}));
  await page.getByRole('slider',{name:'정합 확인할 현재 CT 절편'}).focus();await page.keyboard.press('ArrowRight');await page.keyboard.press('Tab');
  // Commit the slider explicitly with an actual mouse click at its right end.
  const slider=page.getByRole('slider',{name:'정합 확인할 현재 CT 절편'});await slider.press('End');
  await expect(page.getByText('합성 정합 단면 오류',{exact:true})).toBeVisible();
  await expect(page.locator('canvas[aria-label="강체 정합을 적용한 이전 CT 단면"]')).toHaveCount(0);
});

test('evaluation inputs require source and complete counts without becoming clinical approval',async({page})=>{
  await page.goto('/#evaluation');await selectCurrent(page);
  await page.getByRole('button',{name:'전문 검토 정답·계수 등록 (자료 확보 후)',exact:true}).click();
  const save=page.getByRole('button',{name:'검토자 제공 평가 계수 저장',exact:true});await expect(save).toBeDisabled();
  await page.getByRole('textbox',{name:'평가용 비식별 환자 그룹 (선택)'}).fill('synthetic-review-group');
  await page.getByRole('textbox',{name:'평가 검토자 식별'}).fill('SYNTHETIC REVIEWER — NOT A CLINICAL CASE');
  await page.getByRole('textbox',{name:'정답 자료 출처·판정 기준'}).fill('known synthetic count-entry test only');
  await page.getByRole('textbox',{name:'정답 파일 SHA-256'}).fill(createHash('sha256').update('synthetic annotation').digest('hex'));
  await page.getByRole('spinbutton',{name:'결절 정답과 연결된 제안 TP'}).fill('1');
  const confirm=page.getByRole('checkbox',{name:'검토자가 확인한 정답 출처·계수와 선택 검사/환자 그룹이 맞음을 확인했습니다'});
  await confirm.check();await save.click();await expect(page.getByText(/평가한 종류는 TP\/FP\/FN을 모두/)).toBeVisible();
  await page.getByRole('spinbutton',{name:'결절 정답에 없는 제안 FP'}).fill('2');
  await page.getByRole('spinbutton',{name:'결절 모델이 놓친 정답 FN'}).fill('3');
  await confirm.check();await save.click();
  await expect(page.getByText('검토자 제공 평가 계수를 저장했습니다. 임상 인수 상태와는 별개입니다.',{exact:true})).toBeVisible();
  const result=await(await page.request.get('/api/evaluation')).json();
  expect(result.clinical_acceptance).toBe('not_established');
  expect(result.metrics.test.nodule.sensitivity).toBe(.25);
  expect(result.metrics.test.pleural_effusion.cases).toBe(0);
  expect(result.metrics.test.pleural_effusion.sensitivity).toBeNull();
  await page.setViewportSize({width:390,height:844});
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
});

test('unsaved notes return to their own study and never populate a different source',async({page})=>{
  await page.goto('/#integrated');await selectCurrent(page);
  const card=()=>page.locator('[data-proposal-ref]').first();
  await card().getByRole('button',{name:'측정·출처와 검토 기록',exact:true}).click();
  await card().getByRole('textbox',{name:'CT 후보 검토 메모'}).fill('합성 현재 검사만의 초안');
  await page.getByRole('combobox',{name:'작업할 검사'}).click();
  await page.getByRole('option').filter({hasText:'20250102'}).click();
  await card().getByRole('button',{name:'측정·출처와 검토 기록',exact:true}).click();
  await expect(card().getByRole('textbox',{name:'CT 후보 검토 메모'})).toHaveValue('');
  await card().getByRole('textbox',{name:'CT 후보 검토 메모'}).fill('합성 이전 검사만의 초안');
  await selectCurrent(page);
  await card().getByRole('button',{name:'측정·출처와 검토 기록',exact:true}).click();
  await expect(card().getByRole('textbox',{name:'CT 후보 검토 메모'})).toHaveValue('합성 현재 검사만의 초안');
  await card().getByRole('button',{name:'저장 전 초안 버리기',exact:true}).click();
  await page.getByRole('combobox',{name:'작업할 검사'}).click();
  await page.getByRole('option').filter({hasText:'20250102'}).click();
  await card().getByRole('button',{name:'측정·출처와 검토 기록',exact:true}).click();
  await expect(card().getByRole('textbox',{name:'CT 후보 검토 메모'})).toHaveValue('합성 이전 검사만의 초안');
  await card().getByRole('button',{name:'저장 전 초안 버리기',exact:true}).click();
});
