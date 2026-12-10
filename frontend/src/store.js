// 全局状态。成绩数据只存在本机浏览器（localStorage），后端不保存。
import { reactive, watch } from 'vue'

const KEY = 'course-agent-state-v1'
const saved = JSON.parse(localStorage.getItem(KEY) || 'null')

export const store = reactive(
  saved || {
    program: '计算机科学与技术',
    grade: 2023,
    profile: null, // 去掉个人信息后的成绩数据
    audit: null,
    candidates: [], // 可勾选为「本学期在读」的课
    preference: { mode: 'balanced', max_credits: null, min_credits: null, include: [], exclude: [], from_scratch: false },
    chat: [],
    failedAsked: [], // 已经问过的挂科课
  },
)

watch(store, (v) => localStorage.setItem(KEY, JSON.stringify(v)), { deep: true })

export function resetStore() {
  localStorage.removeItem(KEY)
  location.href = '/import'
}

export const MODE_LABEL = { light_senior: '大四尽量少课', balanced: '每学期尽量平均', none: '不限（选课最少）' }
