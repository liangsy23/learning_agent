import {defineConfig} from '@playwright/test';

const preview=process.env.ALAN_TEST_PREVIEW==='1';
const executablePath=process.env.ALAN_CHROMIUM_PATH;
const baseURL=preview?'http://127.0.0.1:4173':'http://127.0.0.1:5173';
export default defineConfig({
  webServer:preview?{
    command:'npm run preview',url:baseURL+'/courses',
    env:{ALAN_BACKEND:'http://127.0.0.1:18081'},
  }:undefined,
  testDir:'./tests',
  ...(process.env.ALAN_TEST_MODEL==='1'?{testMatch:'**/model.live.mjs'}:{}),
  workers:1,
  use:{baseURL,...(executablePath?{launchOptions:{executablePath}}:{channel:process.env.ALAN_BROWSER || 'chrome'}),
       viewport:{width:1366,height:880},screenshot:'only-on-failure'},
  expect:{timeout:10000},
  timeout:45000,
});
