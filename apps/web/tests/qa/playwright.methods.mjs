import {defineConfig} from '@playwright/test';
export default defineConfig({
  testDir:'.',testMatch:'cross17.qa.mjs',workers:1,retries:0,reporter:'line',timeout:45000,
  use:{baseURL:'http://127.0.0.1:5179',channel:'msedge',viewport:{width:1366,height:880},trace:'off',screenshot:'off',video:'off'}
});
