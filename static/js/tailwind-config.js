// static/js/tailwind-config.js — 全站统一 Tailwind 色彩配置
// 所有页面引用此文件替代内联 tailwind.config，确保视觉一致性
tailwind.config = {
  theme: {
    extend: {
      colors: {
        "primary": "#006D40",
        "on-primary": "#ffffff",
        "primary-container": "#83F6B2",
        "on-primary-container": "#002111",
        "primary-fixed": "#a0f4c4",
        "secondary": "#006688",
        "on-secondary": "#ffffff",
        "secondary-container": "#c2e8ff",
        "tertiary": "#87512A",
        "tertiary-container": "#ffdcc7",
        "error": "#ba1a1a",
        "error-container": "#ffdad6",
        "surface": "#F5FAF6",
        "surface-bright": "#F5FAF6",
        "surface-container-low": "#EEF4EF",
        "surface-container": "#E8EEE9",
        "surface-container-high": "#E2E8E3",
        "surface-container-highest": "#DCE2DD",
        "surface-container-lowest": "#ffffff",
        "on-surface": "#1C1B1B",
        "on-surface-variant": "#3F4841",
        "outline-variant": "#BFC9C0",
        "outline": "#6F796F",
        "background": "#F5FAF6",
        "darkGreen": "#1E9E5E",
      },
      fontFamily: {
        "headline": ["Manrope", "sans-serif"],
        "body": ["Inter", "sans-serif"],
      },
    },
  },
};
