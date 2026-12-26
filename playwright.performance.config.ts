// This opt-in test serves the explicit local private-data QA copy only. All
// reports remain Git-excluded; no screenshots/trace/video are requested.
import {defineConfig} from '@playwright/test';
export default defineConfig({testDir:'./tests/performance',workers:1,timeout:180000,
  use:{baseURL:'http://127.0.0.1:8006',channel:'msedge',headless:true,viewport:{width:1920,height:1080},trace:'off',video:'off',screenshot:'off'},
  outputDir:'data/qa-day-finish/performance-browser',reporter:'list',
  webServer:{command:'.venv\\Scripts\\python.exe -m uvicorn backend.qa_profile_server:app --host 127.0.0.1 --port 8006 --no-access-log',url:'http://127.0.0.1:8006/api/health',reuseExistingServer:false,timeout:60000}});
