import { expect, test } from '@playwright/test';

// RL-130: one sidebar button saves a report of the open tab, then offers
// Share, Print and Download.
test('Save test report covers the open tab and opens a printable report', async ({ page }) => {
  await page.goto('/');
  await page.getByRole('tab', { name: 'Saved receipts' }).click();
  await expect(page.getByRole('tab', { name: 'Saved receipts' })).toHaveAttribute('aria-selected', 'true');

  await page.getByRole('button', { name: 'Save test report' }).click();
  const sidebar = page.getByTestId('stSidebar');
  await expect(sidebar.getByText(/Saved TR-\d{4}-\d{2}-\d{2}-\d{4}-Saved/)).toBeVisible();
  await expect(sidebar.getByRole('button', { name: '⬇ HTML' })).toBeVisible();
  await expect(sidebar.getByRole('button', { name: '⬇ JSON' })).toBeVisible();

  const frame = sidebar.frameLocator('iframe').first();
  const reportPage = page.waitForEvent('popup');
  await frame.getByRole('button', { name: 'Print report' }).click();
  const popup = await reportPage;
  await expect(popup.getByRole('heading', { name: 'TalliUpper test report' })).toBeVisible();
  await expect(popup.getByText('Parameters used')).toBeVisible();
  await popup.close();
});
