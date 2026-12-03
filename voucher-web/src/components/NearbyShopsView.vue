<script setup lang="ts">
/**
 * 附近商铺（一级导航页）
 *
 * 数据链路：本组件拿「我」在哪 + 选了哪个类型 + 要多远范围，向后端要一页按距离排好的店。
 *   定位坐标  —— navigator.geolocation 自动取；被拒/超时就退到手动输入经纬度
 *   类型列表  —— GET /api/shop/types（复用发布笔记那套，做成一排 Tab）
 *   搜索半径  —— 一排 1/5/10/20 公里的档位，作为 radius 传给后端
 *   附近店铺  —— GET /api/shop/of/type?typeId=&x=&y=&radius=，后端用 Redis GEOSEARCH 算距离
 *
 * 为什么要「自动 + 手动」两条路：
 *   浏览器定位在很多情况下拿不到 —— 用户点了「拒绝」、Windows 关了「位置服务」、
 *   或者页面不是 https / localhost（非安全上下文里 geolocation 直接被禁用）。
 *   只留自动那条的话，一旦失败整页就是个空洞，连演示都做不了。所以失败时
 *   给一个手动填经纬度的入口兜底，保证这个功能随时能跑起来。
 *
 * ⚠️ 坐标对应的方向别搞反：x = 经度（longitude），y = 纬度（latitude）。
 *    geolocation 给的 coords 里两个都有，放反了会偏出好几公里而且不报错。
 */
import { computed, onMounted, ref } from 'vue'
import { fetchShopTypes, fetchShopsByType } from '@/api/note'
import type { ShopTypeItem, ShopWithDistance } from '@/types/note'

// ---- 店铺类型（做成一排 Tab）----
const types = ref<ShopTypeItem[]>([])
const typesError = ref('')
const activeTypeId = ref<number | null>(null)

// ---- 我在哪 ----
/** 当前位置。null 表示还没拿到，此时不请求店铺 */
const coords = ref<{ x: number; y: number } | null>(null)
/** 坐标的来源，决定上面那行状态文案，也解释「为什么是手动填的」 */
const coordsFrom = ref<'geo' | 'manual' | ''>('')
/** 正在向浏览器要位置（geolocation 回调是异步的，中间要有个转圈） */
const locating = ref(false)
/** 自动定位失败的原因；非空时会把手动输入面板亮出来 */
const geoError = ref('')
const manualOpen = ref(false)
const manualX = ref('')
const manualY = ref('')
const manualError = ref('')

// ---- 店铺列表 ----
const shops = ref<ShopWithDistance[]>([])
const loading = ref(false)
const error = ref('')

/** 可选的搜索半径档位（公里）。默认 5，和后端 Query 的默认值一致 */
const RADIUS_OPTIONS = [1, 5, 10, 20]
/** 当前选中的搜索半径（公里）—— 交给后端喂给 GEOSEARCH */
const radius = ref(5)

const activeTypeName = computed(
  () => types.value.find((t) => t.id === activeTypeId.value)?.name ?? ''
)

// 坐标格式化：默认只留 4 位小数（约 10 米级），够看又不至于太长
function fmtCoord(value: number): string {
  return value.toFixed(4)
}

function geoMessage(err: GeolocationPositionError): string {
  // 这三个码是规范定死的：1=拒绝授权，2=位置不可用，3=超时
  switch (err.code) {
    case err.PERMISSION_DENIED:
      return '你拒绝了定位授权。可以点浏览器地址栏的锁图标重新允许，或在下面手动填经纬度。'
    case err.POSITION_UNAVAILABLE:
      return '系统拿不到位置（可能是关了「位置服务」）。手动填一下经纬度就能继续。'
    case err.TIMEOUT:
      return '定位超时了，重试一次，或者在下面手动填经纬度。'
    default:
      return '定位失败，请手动填写经纬度。'
  }
}

// ===========================================================================
// 取数
// ===========================================================================
async function loadTypes() {
  typesError.value = ''
  try {
    types.value = await fetchShopTypes()
    // 默认停在第一个类型上（种子里第一个通常是「美食」），省得用户还要自己点一下
    if (types.value.length > 0 && activeTypeId.value === null) {
      activeTypeId.value = types.value[0]!.id
    }
  } catch (err) {
    typesError.value = err instanceof Error && err.message ? err.message : '店铺类型加载失败'
  }
  maybeLoad()
}

async function loadShops() {
  // 两个前提缺一不可：选了类型 + 知道我在哪
  if (activeTypeId.value === null || coords.value === null) return

  loading.value = true
  error.value = ''
  try {
    shops.value = await fetchShopsByType(
      activeTypeId.value,
      coords.value.x,
      coords.value.y,
      radius.value
    )
  } catch (err) {
    error.value = err instanceof Error && err.message ? err.message : '附近店铺加载失败'
    shops.value = []
  } finally {
    loading.value = false
  }
}

/**
 * 类型和坐标是两条独立异步链（一个走 MySQL、一个走浏览器定位），
 * 谁先回来不一定。用它做收口：两个都齐了才真正发请求，避免漏加载或重复加载。
 */
function maybeLoad() {
  if (activeTypeId.value === null || coords.value === null) return
  void loadShops()
}

// ===========================================================================
// 定位
// ===========================================================================
function locate() {
  geoError.value = ''
  manualError.value = ''

  if (!('geolocation' in navigator)) {
    geoError.value = '当前浏览器不支持定位，请在下面手动填写经纬度。'
    manualOpen.value = true
    return
  }

  locating.value = true
  navigator.geolocation.getCurrentPosition(
    (pos) => {
      // ⚠️ 经度放 x、纬度放 y —— 和后端 GEOADD / GEOSEARCH 的顺序一致
      coords.value = { x: pos.coords.longitude, y: pos.coords.latitude }
      coordsFrom.value = 'geo'
      locating.value = false
      maybeLoad()
    },
    (err) => {
      locating.value = false
      geoError.value = geoMessage(err)
      // 自动失败就先把手动面板放出来，别让用户对着一个空页面发愁
      manualOpen.value = true
    },
    // maximumAge 给 1 分钟：短时间内在同一片区域反复定位没必要每次都重新测
    { enableHighAccuracy: false, timeout: 8000, maximumAge: 60_000 }
  )
}

function applyManual() {
  const x = Number(manualX.value)
  const y = Number(manualY.value)

  // 经度 ±180、纬度 ±90 —— 顺手做个范围校验，填反/填错能当场拦下，
  // 否则会传一个非法值给 GEOADD 那种坐标，结果会莫名其妙
  if (!Number.isFinite(x) || !Number.isFinite(y)) {
    manualError.value = '请填写数字'
    return
  }
  if (x < -180 || x > 180) {
    manualError.value = '经度要在 -180 ~ 180 之间'
    return
  }
  if (y < -90 || y > 90) {
    manualError.value = '纬度要在 -90 ~ 90 之间'
    return
  }

  coords.value = { x, y }
  coordsFrom.value = 'manual'
  manualOpen.value = false
  manualError.value = ''
  maybeLoad()
}

function switchType(id: number) {
  if (id === activeTypeId.value) return
  activeTypeId.value = id
  void loadShops()
}

/**
 * 换搜索半径。它只改「找多远范围」，和类型是正交的两个维度，所以不动 activeTypeId。
 * 坐标没变就不用重新定位，直接按新半径重查一遍即可。
 */
function switchRadius(km: number) {
  if (km === radius.value) return
  radius.value = km
  if (coords.value !== null) void loadShops()
}

// ===========================================================================
// 展示
// ===========================================================================
/** 距离 < 1km 用米，否则用公里留一位 —— 0.95 显示成「950m」比「1.0km」直观 */
function formatDistance(km: number): string {
  if (!Number.isFinite(km)) return ''
  if (km < 1) return `${Math.round(km * 1000)}m`
  return `${km.toFixed(1)}km`
}

/** 库里的 score 乘了 10（37 = 3.7 分），展示时除回来 */
function formatScore(score?: number | null): string {
  if (score === null || score === undefined) return ''
  return (score / 10).toFixed(1)
}

onMounted(() => {
  void loadTypes()
  locate()
})
</script>

<template>
  <section class="nearby">
    <header class="nearby__head">
      <div>
        <h2 class="nearby__title">附近商铺</h2>
        <p class="nearby__sub">
          以你的位置为圆心，{{ radius }} 公里内按距离由近到远排列
        </p>
      </div>

      <!-- 定位状态条：一行说清「我在哪 / 怎么来的 / 要不要重来」 -->
      <div class="loc">
        <template v-if="locating">
          <span class="loc__dot loc__dot--busy" />
          <span class="loc__text">正在获取你的位置…</span>
        </template>
        <template v-else-if="coords">
          <span class="loc__dot" />
          <span class="loc__text">
            {{ coordsFrom === 'geo' ? '当前位置' : '手动位置' }}：经度 {{ fmtCoord(coords.x) }}，纬度
            {{ fmtCoord(coords.y) }}
          </span>
        </template>
        <template v-else>
          <span class="loc__dot loc__dot--off" />
          <span class="loc__text">尚未定位</span>
        </template>

        <button type="button" class="loc__btn" @click="locate">重新定位</button>
        <button
          type="button"
          class="loc__btn"
          @click="manualOpen = !manualOpen"
        >
          {{ manualOpen ? '收起手动输入' : '手动输入' }}
        </button>
      </div>
    </header>

    <!-- 自动定位失败的说明（成功时不占位置） -->
    <p v-if="geoError && !manualOpen" class="nearby__warn">{{ geoError }}</p>

    <!-- 手动填经纬度：自动定位的兜底入口 -->
    <div v-if="manualOpen" class="manual">
      <p class="manual__tip">
        {{ geoError || '直接填一串经纬度即可（比如上海人民广场约：经度 121.4737，纬度 31.2304）' }}
      </p>
      <div class="manual__row">
        <label class="manual__field">
          <span>经度 (x)</span>
          <input v-model="manualX" type="number" step="0.0001" placeholder="121.4737" />
        </label>
        <label class="manual__field">
          <span>纬度 (y)</span>
          <input v-model="manualY" type="number" step="0.0001" placeholder="31.2304" />
        </label>
        <button type="button" class="btn btn--primary" @click="applyManual">用这个坐标找店</button>
      </div>
      <p v-if="manualError" class="manual__err">{{ manualError }}</p>
    </div>

    <!-- 类型 Tab：id 是 -1 之类的假值时对应不上店铺，所以直接用后端返回的列表 -->
    <nav v-if="types.length" class="tabs" aria-label="店铺类型">
      <button
        v-for="type in types"
        :key="type.id"
        type="button"
        class="tabs__item"
        :class="{ 'tabs__item--active': type.id === activeTypeId }"
        :aria-current="type.id === activeTypeId"
        @click="switchType(type.id)"
      >
        {{ type.name }}
      </button>
    </nav>

    <!-- 距离档位。和「类型」是正交的两个筛选条件：类型决定「看什么店」，
         它决定「看多远范围内」——所以换它不用重新定位，按新半径重查即可 -->
    <div class="radius" aria-label="搜索距离">
      <span class="radius__label">距离范围</span>
      <button
        v-for="km in RADIUS_OPTIONS"
        :key="km"
        type="button"
        class="radius__item"
        :class="{ 'radius__item--active': km === radius }"
        :aria-current="km === radius"
        @click="switchRadius(km)"
      >
        {{ km }}km
      </button>
    </div>

    <!-- 类型都拉不到：多半是后端没起或表没建 -->
    <div v-if="typesError" class="state state--error">
      <p>{{ typesError }}</p>
      <p class="state__hint">需要后端 <code>GET /api/shop/types</code>（表：tb_shop_type）</p>
      <button class="btn btn--ghost" @click="loadTypes">重试</button>
    </div>

    <template v-else>
      <!-- 还没定位，先把话说清楚，别让用户以为卡住了 -->
      <div v-if="locating && !coords" class="state">正在定位，稍候…</div>
      <div v-else-if="!coords" class="state">
        <p>还没拿到你的位置</p>
        <p class="state__hint">点上面的「重新定位」，或「手动输入」一串经纬度</p>
      </div>

      <div v-else-if="loading" class="state">正在按距离找店…</div>

      <div v-else-if="error" class="state state--error">
        <p>{{ error }}</p>
        <p class="state__hint">需要后端 <code>GET /api/shop/of/type</code>，且该类型的 GEO 集合已写入</p>
        <button class="btn btn--ghost" @click="loadShops">重新加载</button>
      </div>

      <div v-else-if="shops.length === 0" class="state">
        <p>{{ radius }} 公里内的「{{ activeTypeName }}」还没有收录的店铺</p>
        <p class="state__hint">换个类型、把距离调大一点，或把手动坐标挪到商家附近</p>
      </div>

      <div v-else class="shops">
        <article v-for="shop in shops" :key="shop.id" class="shop">
          <div class="shop__top">
            <h3 class="shop__name">{{ shop.name }}</h3>
            <span class="shop__dist">{{ formatDistance(shop.distance) }}</span>
          </div>

          <p v-if="shop.area" class="shop__area">{{ shop.area }}</p>
          <p class="shop__addr">{{ shop.address }}</p>

          <div class="shop__meta">
            <span v-if="shop.avgPrice != null" class="shop__price">人均 ¥{{ shop.avgPrice }}</span>
            <span v-if="shop.score != null" class="shop__score">
              <strong>{{ formatScore(shop.score) }}</strong> 分
            </span>
            <span v-if="shop.openHours" class="shop__hours">{{ shop.openHours }}</span>
          </div>
        </article>
      </div>
    </template>
  </section>
</template>

<style scoped>
.nearby {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.nearby__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
}

.nearby__title {
  margin: 0;
  font-size: 20px;
  font-weight: 800;
}

.nearby__sub {
  margin: 4px 0 0;
  color: var(--color-text-3);
  font-size: 12px;
}

.nearby__warn {
  margin: 0;
  padding: 10px 14px;
  border-radius: var(--radius-md);
  background: #fff7e6;
  color: #ad6800;
  font-size: 13px;
}

/* ---- 定位状态条 ---- */
.loc {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 12px;
  background: var(--color-card);
  border-radius: 999px;
  box-shadow: var(--shadow-card);
  flex-wrap: wrap;
}

.loc__dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #12a150;
  flex: none;
}

.loc__dot--busy {
  background: var(--color-primary);
  animation: loc-pulse 1s ease-in-out infinite;
}

.loc__dot--off {
  background: var(--color-text-3);
}

@keyframes loc-pulse {
  0%,
  100% {
    opacity: 1;
  }
  50% {
    opacity: 0.35;
  }
}

.loc__text {
  color: var(--color-text-2);
  font-size: 12px;
}

.loc__btn {
  padding: 5px 12px;
  border-radius: 999px;
  background: #f2f3f5;
  color: var(--color-text-2);
  font-size: 12px;
  font-weight: 600;
  transition: all 0.15s ease;
}

.loc__btn:hover {
  background: #fff1e8;
  color: var(--color-primary);
}

/* ---- 手动输入面板 ---- */
.manual {
  padding: 14px 16px;
  background: var(--color-card);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-card);
}

.manual__tip {
  margin: 0 0 12px;
  color: var(--color-text-2);
  font-size: 13px;
}

.manual__row {
  display: flex;
  align-items: flex-end;
  gap: 12px;
  flex-wrap: wrap;
}

.manual__field {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 12px;
  color: var(--color-text-2);
}

.manual__field input {
  width: 150px;
  padding: 8px 10px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-md);
  font-size: 14px;
  outline: none;
  transition: border-color 0.15s ease;
}

.manual__field input:focus {
  border-color: var(--color-primary);
}

.manual__err {
  margin: 10px 0 0;
  color: var(--color-danger);
  font-size: 12px;
}

/* ---- 类型 Tab（样式沿用 DiscoverView 那条橙色横线）---- */
.tabs {
  display: flex;
  gap: 24px;
  padding: 0 6px;
  border-bottom: 1px solid var(--color-border);
  overflow-x: auto;
}

.tabs__item {
  position: relative;
  padding: 10px 2px 12px;
  color: var(--color-text-2);
  font-size: 14px;
  font-weight: 600;
  white-space: nowrap;
  transition: color 0.15s ease;
}

.tabs__item:hover,
.tabs__item--active {
  color: var(--color-primary);
}

.tabs__item--active::after {
  content: '';
  position: absolute;
  right: 0;
  bottom: -1px;
  left: 0;
  height: 2px;
  border-radius: 2px;
  background: var(--color-primary);
}

/* ---- 距离档位（胶囊按钮）---- */
.radius {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.radius__label {
  color: var(--color-text-3);
  font-size: 12px;
}

.radius__item {
  padding: 5px 14px;
  border: 1px solid var(--color-border);
  border-radius: 999px;
  background: #fff;
  color: var(--color-text-2);
  font-size: 13px;
  font-weight: 600;
  transition: all 0.15s ease;
}

.radius__item:hover {
  border-color: var(--color-primary);
  color: var(--color-primary);
}

.radius__item--active {
  border-color: var(--color-primary);
  background: var(--color-primary);
  color: #fff;
}

/* ---- 店铺网格 ---- */
.shops {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
  gap: 14px;
  align-items: stretch;
}

.shop {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 16px;
  background: var(--color-card);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-card);
  transition: transform 0.15s ease, box-shadow 0.15s ease;
}

.shop:hover {
  transform: translateY(-2px);
  box-shadow: 0 6px 20px rgba(31, 35, 41, 0.1);
}

.shop__top {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 10px;
}

.shop__name {
  margin: 0;
  font-size: 15px;
  font-weight: 700;
}

.shop__dist {
  flex: none;
  padding: 2px 8px;
  border-radius: 999px;
  background: #fff1e8;
  color: var(--color-primary);
  font-size: 12px;
  font-weight: 700;
}

.shop__area {
  margin: 0;
  color: var(--color-text-3);
  font-size: 12px;
}

.shop__addr {
  margin: 0;
  color: var(--color-text-2);
  font-size: 13px;
}

.shop__meta {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-top: auto;
  padding-top: 8px;
  border-top: 1px solid var(--color-border);
  color: var(--color-text-2);
  font-size: 12px;
}

.shop__price {
  color: var(--color-primary);
  font-weight: 700;
}

.shop__score strong {
  color: #fa8c16;
  font-size: 14px;
}

.shop__hours {
  margin-left: auto;
  color: var(--color-text-3);
}

/* ---- 三态（和 NoteFeed 同一套样式）---- */
.state {
  padding: 48px 16px;
  color: var(--color-text-2);
  background: var(--color-card);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-card);
  text-align: center;
}

.state p {
  margin: 0;
}

.state--error {
  color: var(--color-danger);
}

.state__hint {
  margin-top: 6px !important;
  color: var(--color-text-3);
  font-size: 12px;
  line-height: 1.7;
}

.state__hint code {
  padding: 1px 5px;
  border-radius: 4px;
  background: #f2f3f5;
  color: var(--color-text-2);
  font-size: 12px;
}

.btn {
  padding: 8px 22px;
  border-radius: 999px;
  font-size: 14px;
  font-weight: 600;
  transition: all 0.15s ease;
}

.btn--primary {
  background: var(--color-primary);
  color: #fff;
}

.btn--primary:hover {
  background: var(--color-primary-dark);
}

.btn--ghost {
  margin-top: 12px;
  border: 1px solid var(--color-border);
  background: #fff;
  color: var(--color-text-2);
}

.btn--ghost:not(:disabled):hover {
  border-color: var(--color-primary);
  color: var(--color-primary);
}
</style>
