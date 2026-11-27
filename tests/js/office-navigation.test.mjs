import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';

const moduleURL = (source) => `data:text/javascript;base64,${Buffer.from(source).toString('base64')}`;
const state = await readFile(new URL('../../ai_neo/static/office/work-state.js', import.meta.url), 'utf8');
const navigation = await readFile(new URL('../../ai_neo/static/office/navigation.js', import.meta.url), 'utf8');
const { createNavigation } = await import(moduleURL(navigation.replace('./work-state.js', moduleURL(state))));
const character = {
  id: 'employee', index: 0, room: { x: 0, z: -8 },
  data: { task: 'Đã gửi bản nháp · chờ bạn duyệt', busy: false, place: 2 },
  group: { position: { x: 0, z: -8 } }, route: [],
};
const leisure = [0, 1, 2, 3, 4].map((i) => ({ x: i * 6, z: 8, seller: { group: { position: { x: i * 6, z: 8 } } } }));
const office = {
  mount: { dataset: {} }, staff: { characters: [character] },
  world: { leisureZ: 8, leisure, reducedMotion: false },
  speech: { latestDialogues: [], encounters: new Map(), playedTurns: new Set() },
};
const walking = createNavigation(office);
assert.equal(character.place, 2, 'A waiting job must not pin its owner to a desk');
assert.equal(character.destination.x, leisure[2].seller.group.position.x - .5);
character.data.busy = true;
walking.chooseLeisure(character);
assert.equal(character.place, null, 'Ordinary active work returns the character to the department');
assert.equal(character.destination.z, character.room.z + .7);
character.data.busy = false;
character.data.task = 'Đang xử lý bằng model';
character.data.wallet = { hunger: 90, visit: { id: 'meal-loan', place: 4, kind: 'loan' } };
walking.chooseLeisure(character);
assert.equal(character.place, 4, 'The server can authorize a meal break without clearing the running job');
console.log('Office navigation: waiting work and urgent meal breaks reach their destinations.');
