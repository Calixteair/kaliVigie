import { svelteTesting } from '@testing-library/svelte/vite';
import { defineConfig, mergeConfig } from 'vitest/config';
import vite from './vite.config.ts';

// Les tests de composants tournent dans jsdom (docblock `@vitest-environment jsdom` en tête de fichier).
export default mergeConfig(vite, defineConfig({ plugins: [svelteTesting()] }));
