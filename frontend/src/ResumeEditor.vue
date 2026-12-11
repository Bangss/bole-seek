<script setup lang="ts">
import { key } from './api'
import type { ResumeContent, SectionKind } from './types'

const content = defineModel<ResumeContent>({ required: true })
const kinds: { key: SectionKind; name: string }[] = [
  { key: 'profile', name: '基本信息' }, { key: 'work', name: '工作经历' },
  { key: 'project', name: '项目经历' }, { key: 'education', name: '教育经历' },
  { key: 'skill', name: '专业技能' }, { key: 'other', name: '其他' },
]

function addSection() {
  content.value.sections.push({ id: key(), title: '其他', kind: 'other', items: [{ id: key(), text: '' }] })
}
</script>

<template>
  <div class="editor">
    <article v-for="(section, index) in content.sections" :key="section.id" class="edit-section">
      <div class="section-controls">
        <label><span>栏目名称</span><input v-model="section.title" maxlength="180" required></label>
        <label><span>栏目类型</span>
          <select v-model="section.kind">
            <option v-for="kind in kinds" :key="kind.key" :value="kind.key">{{ kind.name }}</option>
          </select>
        </label>
        <button type="button" class="text-button danger" @click="content.sections.splice(index, 1)">删除栏目</button>
      </div>
      <div v-for="(item, position) in section.items" :key="item.id" class="line-edit">
        <textarea v-model="item.text" :aria-label="section.title + '条目 ' + (position + 1)" rows="2" maxlength="2000" required />
        <button type="button" class="text-button danger" v-if="section.items.length > 1" @click="section.items.splice(position, 1)">移除</button>
      </div>
      <button type="button" class="text-button" @click="section.items.push({ id: key(), text: '' })">添加条目</button>
    </article>
    <button type="button" class="button secondary" @click="addSection">添加栏目</button>
  </div>
</template>
