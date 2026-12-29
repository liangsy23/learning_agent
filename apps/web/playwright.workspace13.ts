import {defineConfig} from '@playwright/test'
export default defineConfig({
  testDir: './tests', workers: 2, retries: 0, reporter: 'line',
  use:{baseURL:process.env.ALAN_UI_ORIGIN||'http://127.0.0.1:5179',channel:'msedge',viewport:{width:1366,height:820}},
  expect:{timeout:5000},timeout:30000
})
