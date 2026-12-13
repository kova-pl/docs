import { defineConfig, passthroughImageService } from 'astro/config';
import starlight from '@astrojs/starlight';
import fs from 'node:fs';

const kovaGrammar = JSON.parse(
  fs.readFileSync(new URL('./grammar/kova.tmLanguage.json', import.meta.url), 'utf-8')
);

const kovaShikiLang = {
  ...kovaGrammar,
  name: 'kova',
  aliases: ['keel'],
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
        'Official documentation for the Kova v0.5.0 systems programming language — explicit, deterministic, native-fast.',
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
          translations: { 'zh-CN': '起步' },
          autogenerate: { directory: 'getting-started' },
        },
        {
          label: 'Part II · Core Language',
          translations: { 'zh-CN': '语言核心' },
          autogenerate: { directory: 'core' },
        },
        {
          label: 'Part III · Memory & Errors',
          translations: { 'zh-CN': '内存、所有权与错误' },
          autogenerate: { directory: 'memory' },
        },
        {
          label: 'Part IV · Concurrency & Systems',
          translations: { 'zh-CN': '并发与系统编程' },
          autogenerate: { directory: 'concurrency' },
        },
        {
          label: 'Part V · Toolchain & Agents',
          translations: { 'zh-CN': '工具链与智能体工程' },
          autogenerate: { directory: 'toolchain' },
        },
        {
          label: 'Part VI · Reference Appendices',
          translations: { 'zh-CN': '参考附录' },
          autogenerate: { directory: 'reference' },
        },
        {
          label: 'Standard Library Reference',
          translations: { 'zh-CN': '标准库参考 (std / x)' },
          collapsed: false,
          autogenerate: { directory: 'stdlib' },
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
