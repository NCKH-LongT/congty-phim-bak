import * as THREE from './vendor/three.module.js';
import { GLTFLoader } from './vendor/GLTFLoader.js';
import { clone } from './vendor/SkeletonUtils.js';

const models = new Map();
function load(url) {
  if (!models.has(url)) {
    const manager = new THREE.LoadingManager();
    manager.setURLModifier((resource) => {
      if (resource === url || resource.startsWith('blob:')) return resource;
      throw new Error('Asset cần nhúng toàn bộ texture vào file GLB.');
    });
    models.set(url, new GLTFLoader(manager).loadAsync(url).catch((error) => {
      models.delete(url); throw error;
    }));
  }
  return models.get(url);
}

export async function replaceCharacterModel(character, asset, raycastTargets) {
  const request = character.modelRequest = (character.modelRequest || 0) + 1;
  character.assetError = '';
  const remove = () => {
    if (character.customModel) {
      character.customModel.mixer.stopAllAction();
      character.customModel.mixer.uncacheRoot(character.customModel.model);
      character.group.remove(character.customModel.wrapper);
      const meshes = new Set();
      character.customModel.wrapper.traverse((part) => meshes.add(part));
      for (let i = raycastTargets.length - 1; i >= 0; i--) if (meshes.has(raycastTargets[i])) raycastTargets.splice(i, 1);
      character.customModel = null;
    }
    character.builtInParts.forEach((part) => { part.visible = true; });
  };
  if (!asset) { remove(); return; }
  try {
    const gltf = await load(asset.url);
    if (character.modelRequest !== request) return;
    const model = clone(gltf.scene);
    // Bones must have world matrices before measuring skinned geometry.
    model.updateMatrixWorld(true);
    model.traverse((part) => {
      if (part.isSkinnedMesh) {
        part.skeleton.update();
        part.computeBoundingBox();
        part.computeBoundingSphere();
        part.frustumCulled = false;
      }
    });
    const bounds = new THREE.Box3().setFromObject(model);
    const size = bounds.getSize(new THREE.Vector3());
    if (!Number.isFinite(size.y) || size.y < .00001 || Math.max(size.x, size.z) / size.y > 10) {
      throw new Error('Mô hình không có kích thước nhân vật hợp lệ.');
    }
    const wrapper = new THREE.Group();
    wrapper.scale.setScalar(1.9 / size.y);
    const center = bounds.getCenter(new THREE.Vector3());
    model.position.sub(new THREE.Vector3(center.x, bounds.min.y, center.z));
    wrapper.add(model);
    const mixer = new THREE.AnimationMixer(model);
    const actions = gltf.animations.map((clip) => ({ name: clip.name.toLowerCase(), action: mixer.clipAction(clip) }));
    const morphs = [];
    model.traverse((part) => {
      if (part.isMesh) { part.userData.agentId = character.id; raycastTargets.push(part); }
      if (part.morphTargetDictionary) morphs.push(part);
    });
    remove();
    character.builtInParts.forEach((part) => { part.visible = false; });
    character.group.add(wrapper);
    character.customModel = { model, wrapper, mixer, actions, morphs, mapping: asset.animation_map || {}, current: null };
  } catch (error) {
    if (character.modelRequest !== request) return;
    remove();
    character.assetError = `Không tải được mẫu 3D: ${error.message}. Đang dùng mẫu mặc định.`;
  }
}

export function animateCharacterModel(character, delta, elapsed, speaking) {
  const rig = character.customModel;
  if (!rig) return;
  const moving = !character.riding && !character.talking && character.route.length > 0;
  const activity = character.data.activity || '';
  const mood = character.data.wallet?.mood;
  const stateKey = character.riding ? 'ride' : moving ? 'walk' : speaking || character.talking ? 'talk'
    : character.data.work?.status === 'running' ? 'work' : /Đang ăn/.test(activity) ? 'eat'
    : /Đang chơi/.test(activity) ? 'play' : mood === 'buồn' ? 'sad' : mood === 'vui' ? 'happy' : 'idle';
  const state = character.riding ? /sit|seated|driv|ngồi/i : moving ? /walk|run|đi bộ/i : speaking || character.talking ? /talk|speak|wave|chào/i
    : stateKey === 'work' ? /work|type|write|desk/i
    : /Đang ăn/.test(activity) ? /eat|drink|ăn/i : /Đang chơi/.test(activity) ? /dance|play|nhảy/i
    : mood === 'buồn' ? /sad|cry|buồn/i : mood === 'vui' ? /happy|cheer|vui/i : /idle|stand|rest/i;
  const selected = rig.actions.find((item) => item.name === rig.mapping[stateKey]?.toLowerCase())
    || rig.actions.find((item) => state.test(item.name))
    || rig.actions.find((item) => /idle|stand|rest/i.test(item.name));
  if (selected?.action !== rig.current) {
    rig.current?.fadeOut(.2);
    rig.current = selected?.action || null;
    rig.current?.reset().fadeIn(.2).play();
  }
  rig.mixer.update(delta);
  rig.wrapper.position.y = character.riding && !/sit|seated|driv|ngồi/i.test(selected?.name || '') ? -.25 : 0;
  rig.wrapper.rotation.z = !selected && moving ? Math.sin(elapsed * 8) * .025 : 0;
  for (const mesh of rig.morphs) {
    for (const [name, index] of Object.entries(mesh.morphTargetDictionary)) {
      if (/mouthSmile|^happy$|^smile$/i.test(name)) mesh.morphTargetInfluences[index] = mood === 'vui' ? .6 : 0;
      else if (/mouthFrown|^sad$/i.test(name)) mesh.morphTargetInfluences[index] = mood === 'buồn' ? .55 : 0;
      else if (/jawOpen|^mouthOpen$|^aa$/i.test(name)) mesh.morphTargetInfluences[index] = speaking ? .15 + Math.abs(Math.sin(elapsed * 8)) * .35 : 0;
      else if (/eyeBlink|^blink$/i.test(name)) mesh.morphTargetInfluences[index] = (elapsed + character.index * .7) % 4.7 < .13 ? 1 : 0;
    }
  }
}
