import { useId, useState } from "react";
import { TYPOGRAPHY_OPTIONS, setTypographyPreference, useTypographyPreference } from "./typographyPreference";

const samples = [
  ["zh-CN", "中英混排", "星光抵达之前", "阳光抵达地球，大约需要 8 分 20 秒。这段距离叫作一个天文单位（AU）。"],
  ["en", "英语", "A sky full of history", "Sunlight takes about 8 minutes and 20 seconds to reach Earth."],
  ["ja", "日语", "星空と時間", "太陽の光が地球に届くまで、約8分20秒かかります。"],
  ["ko", "韩语", "별빛과 시간", "햇빛이 지구에 도달하는 데 약 8분 20초가 걸립니다."],
  ["ar", "阿拉伯语", "رحلة الضوء", "يستغرق ضوء الشمس نحو ٨ دقائق و٢٠ ثانية للوصول إلى الأرض."],
  ["he", "希伯来语", "מסעו של האור", "לאור השמש לוקח כ־8 דקות ו־20 שניות להגיע לכדור הארץ."],
  ["hi", "印地语", "प्रकाश की यात्रा", "सूर्य के प्रकाश को पृथ्वी तक पहुँचने में लगभग 8 मिनट 20 सेकंड लगते हैं।"],
  ["th", "泰语", "การเดินทางของแสง", "แสงจากดวงอาทิตย์ใช้เวลาประมาณ 8 นาที 20 วินาทีในการเดินทางมาถึงโลก"],
  ["ru", "俄语", "Путешествие света", "Солнечный свет достигает Земли примерно за 8 минут и 20 секунд."],
  ["el", "希腊语", "Το ταξίδι του φωτός", "Το φως του Ήλιου φτάνει στη Γη σε περίπου 8 λεπτά και 20 δευτερόλεπτα."],
];

export function TypographySettings() {
  const preset = useTypographyPreference();
  const name = useId();
  const [[lang, , title, text], setSample] = useState(samples[0]);
  return (
    <section className="side-section typography-settings" aria-label="阅读外观">
      <fieldset>
        <legend className="section-title">阅读字体</legend>
        <p className="field-hint">选择后立即生效，仅保存在这台设备上。楷体和仿宋需本机支持，缺少时使用宋体。</p>
        <div className="typography-options">
          {TYPOGRAPHY_OPTIONS.map(option => <label key={option.value} title={option.description} className={preset === option.value ? "is-selected" : ""}>
            <input type="radio" name={name} value={option.value} checked={preset === option.value}
              onChange={() => setTypographyPreference(option.value)}/>
            <span>
              <strong>{option.label}</strong>
              <span className="visually-hidden">{option.description}</span>
              <span className="type-specimen" data-typography={option.value} aria-hidden="true">
                <b>光速</b>每秒约 30 万 km。
              </span>
            </span>
          </label>)}
        </div>
        <label className="typography-language">试读语言
          <select value={lang} onChange={event => setSample(samples[event.target.selectedIndex])}>
            {samples.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </label>
        <div className="typography-preview" aria-label="字体预览" lang={lang} dir="auto">
          <strong>{title}</strong>
          <p>{text}</p>
          <code dir="ltr">t = 8 × 60 + 20 ≈ 500 s</code>
        </div>
      </fieldset>
    </section>
  );
}
