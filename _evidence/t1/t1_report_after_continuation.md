【部分结论尚未核实】

先给结论：**百万单位战争模拟可行，但不能指望“每个单位独立 A* + 全量精确物理 + 每帧 CPU 回读”这种架构**。正确路线是分层：全局导航用流场/势场，局部避障与邻居查询用 GPU 空间网格，状态更新与渲染尽量留在 GPU，CPU 只处理低频逻辑和特例。

下面按你点名的四块拆开说，最后给可落地工程方案。

## 1. GPU compute 瓶颈与可行架构

**主要瓶颈不是 FLOPS，而是这些：**

- 显存带宽与缓存局部性。百万单位每帧读写位置、速度、朝向，数据布局和访问模式决定生死。
- 原子操作冲突。建网格时热点 cell 会大量竞争同一个 atomic counter。
- CPU-GPU 同步。每帧读回 agent 数据给游戏逻辑做决策会直接卡死管线。
- 动态分配。每单位每帧 new/delete、列表扩容，百万规模下 GC 或分配器会崩。
- dispatch/barrier 过多。pass 之间频繁同步会吃掉并行收益。

**可行架构是一条固定的 GPU 管线，而不是一堆零散 kernel。** WebGPU 的百万人群教程给出一个很典型的五 pass 结构：

>> one frame, five compute passes：`clearGrid` 清零计数 → `countAgents` 用 atomic 给每个 agent 分配 cell 内 slot → exclusive prefix sum 把 cell count 变成 offset → `pack indices` 把 agent 索引连续写入每个 cell → `steer` 读旧状态、算邻居力、写入另一个 state buffer。输入输出 buffer 每帧交替，避免 read-after-write 覆盖问题。WebGPU storage barrier 在 dispatch 之间自动插入。
>
> iodiot.github.io 的 WebGPU crowd 指南

这个结构的核心价值是：**agent 数量增长时，建网格仍是 O(N)，邻居查询也 O(N)**，而不是 O(N²)。

如果你的战争模拟里还有“物理/长程力”，cosmos-engine 的 GPU/CPU 优化文档更适合参考。它目标是 **10M+ particles at 60 FPS**，明确：

- `<10K`：直接 O(N²) 精确计算。
- `100K-1M`：Barnes-Hut，O(N log N)。
- `10M+`：Particle-Mesh 为主，O(N)；TreePM/FMM 也可，但更复杂、内存更高。
- PM 用 cuFFT，很 GPU 友好，但 **固定网格分辨率，丢失 short-range detail，必须额外做碰撞检测**。
- 架构上采用“three-tier spatial indexing”。

>> [cosmos-engine docs, main 分支](https://github.com/queelius/cosmos-engine/blob/main/docs/GPU_CPU_OPTIMIZATION.md#1)

**推断**：战争模拟如果只有局部避障和移动，不需要 PM；上文的五 pass 网格足够。PM 适合 flocking、粒子、流体一类长程交互，不是战争模拟的默认选择。

## 2. 空间哈希 / 网格的取舍

直接说判断：**百万单位、有限地图、单位局部密度可预测时，优先 uniform grid，不优先空间哈希。**

验证数据：Chalmers 的一项大规模 flock 模拟研究中，最佳 CPU/GPU 组合是 **CUDA + uniform grid + batching，达到 2,000,000 agents / 30 FPS**。

>> Chalmers 论文条目 / 全文页

Uniform grid 的优势是构建简单、GPU 友好、邻域查询可预测。但它的已知失败模式也很清楚：

- **cell 最大密度过高会导致性能掉到非最优。** 一篇 3D crowd simulation 论文明确说，空间细分方案的上限经常被 cell 密度拖垮。
 >> Neighborhood Grid Data Structure for Massive 3D Crowd Simulation on GPU
- 固定网格还会丢失短程细节，正如 cosmos-engine 对 PM 的说明。

空间哈希适合**无限/稀疏地图**，因为不需要预先覆盖整个世界。但哈希冲突、原子 contention、内存碎片是它的代价。

**工程取舍：**

- 地图有限、单位分布集中在交火区 → uniform grid。
- 地图极大、大量空区域、局部极密 → 粗粒度 uniform grid + 细粒度 spatial hash/hierarchical，避免单 cell 爆炸。
- 不要纠结“哈希还是网格”，先控制 cell size 和每 cell 单位上限。

## 3. 流场寻路在百万单位下的可行性

先说关键结论：**流场在百万单位下是可行的，但它解决的是“很多单位去少数目标”的问题，不是“百万单位各有独立目标”的问题。**

Per-unit A* 的死法很明确：

>> 每个单位独立 A* 的成本 = `units × path length × repath frequency`。五千个单位、几百个节点、每半秒 repath 一次，每秒就要扩展数百万节点，这还没算其他模拟。内存更糟：每个单位拥有 path list，list 是分配，海量分配会跟 GC 对打。流场反转这个关系：不再 per-unit path，而是 per-destination field，每格存方向，单位 O(1) 查表。
>
> Flow fields for 100k units: caching per cluster instead of per unit

所以流场把成本从“单位数量”转移到“目标数量 × 网格大小 × 重建频率”。百万单位只查表，运算量可控。

**但百万单位下有两个约束：**

1. **目标数量必须低。** 如果每支部队都有不同目标，流场优势消失。正确做法是按**团/簇/阵营**共享一个 goal field，而不是每单位一个 destination。
2. **动态障碍物或移动目标不要每帧全量重算。** 高频变化只做局部修正或局部 steering。Desarius 的文章标题就是 100k 单位下按 cluster cache，而不是 per unit cache。

开源实现 NativeFlowField 可以佐证这个方向：

- MIT 许可，Unity DOTS 用 compute shader 生成 flow field。
- 定位是“thousands of agents”，不是百万单位。
- 作者最初用 .NET 实现，不够快；再移植到 Burst/DOTS，仍不够，最后上 GPU compute shader。

>> [Unity 论坛介绍](https://discussions.unity.com/t/nativeflowfield-gpu-powered-flow-field-generation/1676407#1) / [pkglnk 包页](https://www.pkglnk.dev/pkg/nativeflowfield)

**判断**：NativeFlowField 可以作为 Unity 路线下的流场起点，但不要假设它能直接跑百万。百万规模更可能需要**分层流场/分层寻路**：粗网格流场管大方向，局部网格避障管细节。

## 4. 开源实现、性能上限、已知失败模式

| 实现/资料 | 性能上限或定位 | 版本/commit | 失败模式 |
|---|---|---|---|
| cosmos-engine GPU/CPU 优化文档 | 目标 10M+ particles 60 FPS，PM 为核心 | `main` 分支，页面未暴露 commit | PM 固定网格丢短程细节，需额外碰撞检测 |
| Chalmers massive flock 研究 | **2,000,000 agents / 30 FPS**，CUDA + uniform grid + batching | 2019 年论文，未提供代码版本 | 硬件规格未在摘要中给出 |
| Unity GPU boids | 1,000,000 boids，compute shader + indirect rendering | 页面无版本 | 页面未给 FPS；演示主要覆盖 boids 渲染 |
| NativeFlowField | GPU flow field，Unity DOTS，数千 agent 级 | MIT，页面未显式版本；UPM git URL 需自行锁 revision | .NET/Burst 达不到实时规模，需 GPU |
| WebGPU crowd guide | 80×80 grid，五 pass 管线 | 教程无版本 | 教学示例，网格较小，不能直接代表百万上限 |
| Cocos Flownav | 流场 + RVO2 群体导航 | 商业插件 v0.2.0，Creator 3.8.8 | 非开源；RVO2 精确避障在百万规模仍可能瓶颈 |
| Desarius flow field 文章 | per-unit A* 在 5,000 单位开始死，100k 需 cluster cache | 文章无版本 | per-unit path 分配/GC 是主要失败模式 |
| Neighborhood Grid 论文 | GPU crowd simulation | 无版本 | cell 最大密度过高导致不最优 |

补充几点：

- **2M agents / 30 FPS 是目前能引用的硬数据**，但它是 flocking，不是战争模拟。战争模拟多出的 AI 决策、目标选择、状态机、伤害结算会额外吃掉 CPU/GPU 预算。
- **1M boids in Unity** 更接近渲染上限。战争模拟的瓶颈通常不是画出来，而是“让谁打谁”和“让谁走哪”。
- 老旧的 Game Dev Stack Exchange 修订里明确写过 Unity ECS 当时是 preview、not production ready。现在必须采用生产版本并锁版本，不要跟旧 preview。
 >> GameDev StackExchange 修订 274ef478

另外，本次检索有几条源没有读到正文：MDPI PDF 被 robot check 挡住、dumas 被 Anubis PoW 挡住、redalyc proxy error、citeseerx 只剩 Wayback 壳、hrhoo 404。因此上面没有采用这些来源的数据。

## 5. 可落地的工程方案

先定验收线：**先不追求 60 FPS，按 1,000,000 战斗单位 + 30 FPS 做第一里程碑**。60 FPS 放在优化阶段。

### 路线 A：Unity DOTS + Compute Shader，快出原型

适合团队熟悉 Unity，或需要快速迭代玩法。

#### 架构

1. **单位数据**：Entities + SoA 布局，不使用 GameObject per unit。
2. **导航**：
 - 静态地图烘焙到 grid/NavMesh。
 - 团队/集群目标用 flow field；NativeFlowField 可以当基座，但先 benchmark 到目标和单位数上限。
 - 局部避障用 uniform grid + steering，不用每单位 A*。
3. **局部邻居模拟**：
 - 采用 WebGPU guide 的五 pass 管线思路，在 Unity Compute Shader 中实现：
 `clear grid → count agents → prefix sum → pack indices → steer/integrate`
 - 输入输出 buffer 交替，避免同帧读写冲突。
4. **渲染**：
 - 用 Entities Graphics 或 GPU indirect draw，参考 1M boids 的间接渲染思路。
 - 百万单位必须有 LOD、impostor/实例化，不做逐单位 mesh skinning。
5. **CPU 职责**：
 - 只做低频目标选择、队伍状态机、伤害结算、事件触发。
 - 每帧不把 agent 状态 readback 到 CPU。

#### 版本/commit

- NativeFlowField：页面未显示 semver，务必从 UPM git URL 锁 `revision`，不要用浮动 main。
- Unity DOTS/Entities：锁 LTS 对应实体包版本，不用 preview。
- 渲染参考可锁定 ae3d 的文档 commit：
 `47521561101cfbd60a675e1845ec3a6752bd38f1`
 >> ae3d rendering.md, commit pinned
- cosmos-engine 文档只有 `main`，没有 commit；如果要参考它的 PM/three-tier 方案，必须 clone 后锁 commit。

### 路线 B：C++/CUDA 自研，上限更高

适合已有图形工程能力，或需要完全掌控内存和调度。

#### 架构

1. 以 Chalmers 的 `CUDA + uniform grid + batching = 2M agents / 30 FPS` 为基线复现。
2. 所有 agent 状态用 persistent SoA buffer，**运行时不分配任何 per-agent 对象**。
3. 邻居查询：
 - uniform grid，cell size 取局部交互半径附近。
 - count + prefix sum + pack 三步，用 cub/thrust 或手写 atomics。
 - 对热点 cell 做容量限制或 cell 分裂，避免 density 瓶颈。
4. 寻路：
 - 全局 coarse grid 流场，按部队/集群缓存，不用每单位路径。
 - 局部移动只做 steering + 网格邻域避障，不精确求解碰撞。
5. 渲染：
 - GPU indirect draw + instancing。
 - crowd sorted on device，减少 material/state 切换。
6. CPU 侧：
 - 异步，低频读取聚合统计，不读全量单位。

#### 完成标准

- 1M 单位，30 FPS 稳定，地图中等复杂度。
- GPU simulation pass 总时间 < 10ms。
- 寻路重建不会造成每帧卡顿，flow field 更新按目标/集群节流。
- 渲染 draw call 不随单位数线性增长，使用 indirect draw。

最后再压一句：**百万单位战争模拟的第一难点不是画出来，而是避免把“百万单位”偷换成“百万个 A* 请求”和“百万次 CPU readback”。先让数据留在 GPU，路径查询按集群复用，局部行为用网格，才能把百万规模从灾难变成工程问题。**

> 已移除 7 处未读取来源的引用；相关结论未标注为已验证。