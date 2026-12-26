// Run the actual worker queue against delayed and failed GPU readbacks.
import {readFileSync} from "node:fs";
import {test} from "node:test";
import assert from "node:assert/strict";
import vm from "node:vm";

const source=readFileSync(new URL("../static/balanced.mjs",import.meta.url),"utf8");
const code=source.slice(source.indexOf("const batchLimit"),source.indexOf("async function openModel"));

async function fixture({failOnRead,failOnRun,cancelAt}={}) {
  const state={runs:0,reads:0,active:0,peak:0,released:0,retried:[],collisions:0};
  const device={
    createBuffer({size}) {
      const data=new Uint8Array(size);
      return {
        data,
        async mapAsync() {
          const seq=++state.reads;
          this.mapped=true;
          state.peak=Math.max(state.peak,++state.active);
          await new Promise(resolve=>setImmediate(resolve));
          if(seq===failOnRead) {
            this.unmap();
            throw Error("Test read failure");
          }
        },
        getMappedRange(offset,length) {return data.buffer.slice(offset,offset+length);},
        unmap() {this.mapped=false; state.active--;},
        destroy() {if(this.mapped) state.collisions++;}
      };
    },
    queue:{
      writeBuffer(buffer,offset,data) {buffer.value=data[0];},
      submit([copy]) {copy();}
    },
    createCommandEncoder() {
      let copy;
      return {
        copyBufferToBuffer(from,begin,to,offset,length) {
          copy=()=>{
            if(to.mapped) state.collisions++;
            to.data.set(from.data.subarray(begin,begin+length),offset);
          };
        },
        finish() {return copy;}
      };
    }
  };
  const session={
    inputNames:["input"],outputNames:["output"],
    async run({input},{output}) {
      if(++state.runs===failOnRun) throw Error("Test submission failure");
      new Float32Array(output.data.buffer).fill(input.value);
    },
    async release() {state.released++;}
  };
  const ort={env:{webgpu:{device}},Tensor:{fromGpuBuffer:b=>b},InferenceSession:{create:async()=>session}};
  const openModel=async(key,bytes,capture)=>{
    assert.equal(capture,false);
    return {async run({input}) {
      state.retried.push(input.data[0]);
      return {output:{data:input.data.slice()}};
    }};
  };
  const create=vm.runInNewContext(code+";captureModel",{
    ort,openModel,GPUBufferUsage:{},GPUMapMode:{},interrupted:async()=>state.runs===cancelAt
  });
  return {net:await create("model1",new ArrayBuffer(4)),state};
}

const input=new Float32Array(1);
const build=value=>()=>{input[0]=value;return {data:input};};

test("tile readback overlaps work, preserves order and reuses slots safely",async()=>{
  const {net,state}=await fixture();
  const values=[9,7,3,6,8,1,0];
  const outputs=await net.runViews(values.map(build));
  assert.deepEqual(Array.from(outputs,o=>o.data[0]),values);
  assert.equal(state.peak,2);
  assert.equal(state.active,0);
  assert.equal(state.collisions,0);
  const raw=await net.runMany([build(92),build(11)]);
  assert.deepEqual(Array.from(raw,o=>o.data[0]),[92,11]);
  assert.deepEqual(Array.from(outputs,o=>o.data.at(-1)),values);
});

test("a scene cut drains pending reads without submitting the next tile",async()=>{
  const {net,state}=await fixture({cancelAt:2});
  assert.equal((await net.runViews([1,2,3,4].map(build))).length,0);
  assert.equal(state.runs,2);
  assert.equal(state.active,0);
  assert.equal(state.released,0);
});

test("two compact models share an input without sharing results",async()=>{
  const a=await fixture(),b=await fixture({failOnRead:1});
  const same=build(37)();
  const first=await a.net.stage(same);
  const second=await b.net.stage(same);
  assert.equal((await first()).data[0],37);
  assert.equal((await second()).data[0],37);
  assert.equal(a.state.released,0);
  assert.deepEqual(b.state.retried,[37]);
  assert.equal((await (await b.net.stage(build(41)()))()).data[0],41);
  assert.equal(b.state.released,1);
});

for(const error of [{failOnRead:1},{failOnRead:4},{failOnRun:2}]) {
  test("no partial tile votes after "+JSON.stringify(error),async()=>{
    const {net,state}=await fixture(error);
    const builds=[1,2,3,4].map(build);
    assert.equal(await net.runViews(builds),null);
    assert.equal(state.active,0);
    assert.equal(state.collisions,0);
    assert.equal(state.released,1);
    assert.equal(await net.runViews(builds),null);
    await net.runMany(builds);
    assert.deepEqual(state.retried,[1,2,3,4]);
  });
}
