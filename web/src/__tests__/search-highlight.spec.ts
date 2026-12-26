import { describe, expect, it } from 'vitest'
import { createApp } from 'vue'
import SearchHighlight from '../components/SearchHighlight.vue'

function render(marked: string, text?: string) {
  const host = document.createElement('div')
  const app = createApp(SearchHighlight, {text, marked})
  app.mount(host)
  const result = {
    text: host.textContent,
    hits: Array.from(host.querySelectorAll('mark'), el=>el.textContent),
    otherTags: host.querySelectorAll(':not(mark)').length,
  }
  app.unmount()
  return result
}

describe('标准模式资产检索高亮', () => {
  it('保留中文、标点和紧邻的命中词', () => {
    const text = '机构 & 绿色贷款 < 100'
    expect(render('机构 & <mark>绿色</mark><mark>贷款</mark> < 100', text))
      .toEqual({text,hits:['绿色','贷款'],otherTags:0})
  })
  it('只把成对的 mark 分隔符转换为高亮，其他原文均通过文本节点显示', () => {
    const text = '说明：<em>甲</em> &amp; "乙" '
    expect(render(text + '<mark>金额</mark>')).toEqual({text:text+'金额',hits:['金额'],otherTags:0})
  })
  it.each(['<mark>甲','甲</mark>','<mark><mark>甲</mark></mark>','<mark class="x">甲</mark>'])(
    '遇到不完整或带属性的标记时保留原文 %s', text=>{
      expect(render(text)).toEqual({text,hits:[],otherTags:0})
    })
  it('标题以原文为准，忽略不一致的旧版高亮内容', () => {
    expect(render('旧<mark>名称</mark>', '新名称')).toEqual({text:'新名称',hits:[],otherTags:0})
    expect(render('原文 <mark>甲</mark>', '原文 <mark>甲</mark>')).toEqual({text:'原文 <mark>甲</mark>',hits:[],otherTags:0})
  })
})
