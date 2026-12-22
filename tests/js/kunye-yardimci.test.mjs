import { test } from "node:test";
import assert from "node:assert/strict";
import { modelAdi, modelAdlari, sureYaz } from "../../app/web/js/kunye-yardimci.js";

test("süre saniye, dakika ve saat olarak okunur yazılır", () => {
  assert.equal(sureYaz(0), "0 sn");
  assert.equal(sureYaz(42.4), "42 sn");
  assert.equal(sureYaz(60), "1 dk");
  assert.equal(sureYaz(383), "6 dk 23 sn");
  assert.equal(sureYaz(3780), "1 sa 3 dk");
  assert.equal(sureYaz(null), "0 sn");
});

test("ham model kimliği okunur ada döner, ücretli olan işaretlenir", () => {
  assert.equal(modelAdi("vertex/gemini-4-argon"), "4 Argon (ücretli)");
  assert.equal(modelAdi("gemini-3.6-flash"), "3.6 Flash");
  assert.equal(modelAdi("abonelik/gemini-4-neon"), "4 Neon (abonelik)");
  assert.equal(modelAdi("mistral:mistral-medium-latest"), "Mistral Medium Latest");
  assert.equal(modelAdi("gemma-4-31b-it"), "Gemma 4 31B");
  assert.equal(modelAdi("openrouter/google/gemma-4-31b-it:free"), "Gemma 4 31B (OpenRouter)");
  assert.equal(modelAdi("gemma-4-26b-a4b-it"), "Gemma 4 26B");
  assert.equal(modelAdi("openrouter/google/gemma-4-26b-a4b-it:free"), "Gemma 4 26B (OpenRouter)");
  assert.equal(modelAdi("openrouter/meta/muse-ember-1.1:free"), "Muse Ember 1.1 (OpenRouter)");
  assert.equal(modelAdi("cloudflare/gemma-4-26b-a4b-it"), "Gemma 4 26B (Cloudflare)");
  assert.equal(modelAdi("cloudflare/qwen3.8-27b"), "Qwen3.8 27B (Cloudflare)");
  assert.equal(modelAdi("bedrock/google.gemma-4-31b"), "Gemma 4 31B (Bedrock)");
  assert.equal(modelAdi("bedrock/google.gemma-4-26b-a4b"), "Gemma 4 26B (Bedrock)");
  assert.equal(modelAdi("bedrock/google.gemma-4-e2b"), "Gemma 4 E2B (Bedrock)");
  assert.equal(modelAdi("bedrock/qwen.qwen3-235b-a22b-2507"), "Qwen3 235B 2507 (Bedrock)");
  assert.equal(modelAdi("bedrock/openai.gpt-oss-120b"), "Gpt Oss 120B (Bedrock)");
  assert.equal(modelAdi("bedrock/qwen.qwen3-235b-a22b-2507+gemma-onarim"),
    "Qwen3 235B 2507 (Bedrock, Gemma onarımlı)");
  assert.equal(modelAdlari("bedrock/qwen.qwen3-235b-a22b-2507+gemma-onarim + bedrock/google.gemma-4-31b"),
    "Qwen3 235B 2507 (Bedrock, Gemma onarımlı) + Gemma 4 31B (Bedrock)");
});

test("birden çok model birleşik yazılır, tekrar eden ad bir kez geçer", () => {
  assert.equal(modelAdlari("gemini-3.6-flash + vertex/gemini-4-argon"),
    "3.6 Flash + 4 Argon (ücretli)");
  assert.equal(modelAdlari("gemini-3.6-flash + gemini-3.6-flash"), "3.6 Flash");
});
