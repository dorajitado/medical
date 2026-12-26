// Known synthetic image alignment and explicit evaluation count entry only.
import {defineConfig} from '@playwright/test';
export default defineConfig({testDir:'./tests/finish',workers:1,fullyParallel:false,timeout:60000,
  use:{baseURL:'http://127.0.0.1:8007',channel:'msedge',headless:true,viewport:{width:1280,height:900}},
  outputDir:'data/day-finish-browser',reporter:'list',
  webServer:{command:'.venv\\Scripts\\python.exe -m uvicorn backend.qa_finish_server:app --host 127.0.0.1 --port 8007 --no-access-log',url:'http://127.0.0.1:8007/api/health',reuseExistingServer:false,timeout:30000}});
