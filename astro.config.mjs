import { defineConfig, passthroughImageService } from 'astro/config';
import starlight from '@astrojs/starlight';
import fs from 'node:fs';

const kovaGrammar = JSON.parse(
  fs.readFileSync(new URL('./grammar/kova.tmLanguage.json', import.meta.url), 'utf-8')
);

const kovaShikiLang = {
  ...kovaGrammar,
  name: 'kova',
};

const cnamePath = new URL('./public/CNAME', import.meta.url);
const hasCustomDomain = fs.existsSync(cnamePath);
const customDomain = hasCustomDomain ? fs.readFileSync(cnamePath, 'utf-8').trim() : '';
const site = process.env.SITE_URL || (customDomain ? `https://${customDomain}` : 'https://kova-pl.github.io');
const base = process.env.BASE_PATH || (customDomain ? '/' : '/docs');

export default defineConfig({
  site,
  base,
  image: {
    service: passthroughImageService(),
  },
  integrations: [
    starlight({
      title: {
        en: 'Kova Language Book',
        'zh-CN': 'Kova 语言程序设计',
      },
      description:
        'Official documentation for the Kova v0.5.1 systems programming language — explicit, deterministic, native-fast.',
      logo: {
        src: './src/assets/kova-logo.svg',
        alt: 'Kova',
      },
      favicon: '/favicon.svg',
      defaultLocale: 'root',
      locales: {
        root: {
          label: 'English',
          lang: 'en',
        },
        'zh-cn': {
          label: '简体中文',
          lang: 'zh-CN',
        },
      },
      social: [
        {
          icon: 'github',
          label: 'GitHub',
          href: 'https://github.com/kova-pl/kova',
        },
      ],
      editLink: {
        baseUrl: 'https://github.com/kova-pl/docs/edit/main/',
      },
      components: {
        PageTitle: './src/components/PageTitle.astro',
        Hero: './src/components/BookCover.astro',
      },
      customCss: ['./src/styles/kova-theme.css'],
      expressiveCode: {
        shiki: {
          langs: [kovaShikiLang],
        },
        themes: ['vitesse-dark', 'vitesse-light'],
      },
      sidebar: [
        {
          label: 'Part I · Getting Started',
          translations: { 'zh-CN': 'Part I · 认识 Kova' },
          autogenerate: { directory: 'start' },
        },
        {
          label: 'Part II · Core Language',
          translations: { 'zh-CN': 'Part II · 语言核心与抽象' },
          autogenerate: { directory: 'language' },
        },
        {
          label: 'Part III · Memory & Errors',
          translations: { 'zh-CN': 'Part III · 内存、所有权与错误处理' },
          autogenerate: { directory: 'memory' },
        },
        {
          label: 'Part IV · Concurrency & Systems',
          translations: { 'zh-CN': 'Part IV · 并发、静态效应与系统底层' },
          autogenerate: { directory: 'systems' },
        },
        {
          label: 'Part V · Toolchain, Agents & UI',
          translations: { 'zh-CN': 'Part V · 极速工具链、Agent 工程与原生 UI' },
          autogenerate: { directory: 'engineering' },
        },
        {
          label: 'Part VI · Standard Library',
          translations: { 'zh-CN': 'Part VI · 标准库领域指南' },
          collapsed: false,
          autogenerate: { directory: 'stdlib' },
        },
        {
          label: 'Part VI · Reference',
          translations: { 'zh-CN': 'Part VI · 速查参考' },
          collapsed: false,
          autogenerate: { directory: 'reference' },
        },
      ],
    }),
  ],
  markdown: {
    shikiConfig: {
      langs: [kovaShikiLang],
    },
  },
});
