/** 8.1: make/model catalogue of e2e_seed. */
import { expect, type APIRequestContext } from '@playwright/test';

type Item = { id: number; name: string };

/** `make_id` / `model_id` for a listing POST; the pair must exist in the seeded catalogue. */
export async function catalogIds(request: APIRequestContext, make: string, model: string) {
  const makes: Item[] = await (await request.get('/api/v1/local/makes/')).json();
  const foundMake = makes.find((m) => m.name === make);
  expect(foundMake, `e2e_seed: make ${make}`).toBeTruthy();
  const models: Item[] = await (await request.get(`/api/v1/local/makes/${foundMake!.id}/models/`)).json();
  const foundModel = models.find((m) => m.name === model);
  expect(foundModel, `e2e_seed: model ${make} ${model}`).toBeTruthy();
  return { make_id: foundMake!.id, model_id: foundModel!.id };
}
