export const PHONE_PATTERN = /^(?:1[3-9]\d{9}|1000000\d{4})$/;

export const PROVINCES: Record<string, string[]> = {
  河南省: ["郑州市", "洛阳市", "开封市", "安阳市", "新乡市", "焦作市", "许昌市", "南阳市", "商丘市", "信阳市", "周口市", "驻马店市", "平顶山市", "濮阳市", "漯河市", "三门峡市", "鹤壁市"],
  北京市: ["东城区", "西城区", "朝阳区", "海淀区", "丰台区", "石景山区", "通州区", "顺义区", "昌平区", "大兴区"],
  上海市: ["黄浦区", "徐汇区", "长宁区", "静安区", "普陀区", "虹口区", "杨浦区", "浦东新区", "闵行区", "宝山区", "嘉定区", "松江区"],
  广东省: ["广州市", "深圳市", "珠海市", "佛山市", "东莞市", "中山市", "惠州市", "江门市", "汕头市", "湛江市"],
  浙江省: ["杭州市", "宁波市", "温州市", "嘉兴市", "湖州市", "绍兴市", "金华市", "台州市"],
  江苏省: ["南京市", "苏州市", "无锡市", "常州市", "南通市", "扬州市", "徐州市", "泰州市"],
  山东省: ["济南市", "青岛市", "烟台市", "潍坊市", "临沂市", "济宁市", "淄博市", "威海市"],
  湖北省: ["武汉市", "宜昌市", "襄阳市", "荆州市", "黄石市", "十堰市"],
  湖南省: ["长沙市", "株洲市", "湘潭市", "衡阳市", "岳阳市", "常德市"],
  四川省: ["成都市", "绵阳市", "德阳市", "宜宾市", "南充市", "乐山市"],
  河北省: ["石家庄市", "唐山市", "保定市", "邯郸市", "廊坊市", "沧州市", "秦皇岛市"],
  陕西省: ["西安市", "咸阳市", "宝鸡市", "渭南市", "榆林市", "延安市"],
  安徽省: ["合肥市", "芜湖市", "蚌埠市", "阜阳市", "安庆市", "马鞍山市"],
  福建省: ["福州市", "厦门市", "泉州市", "漳州市", "莆田市"],
  江西省: ["南昌市", "赣州市", "九江市", "上饶市", "宜春市"],
  山西省: ["太原市", "大同市", "运城市", "临汾市", "长治市"],
  辽宁省: ["沈阳市", "大连市", "鞍山市", "锦州市"],
  吉林省: ["长春市", "吉林市", "四平市"],
  黑龙江省: ["哈尔滨市", "齐齐哈尔市", "大庆市"],
  天津市: ["和平区", "河东区", "河西区", "南开区", "河北区", "红桥区", "滨海新区"],
  重庆市: ["渝中区", "江北区", "南岸区", "九龙坡区", "沙坪坝区", "渝北区"],
  广西壮族自治区: ["南宁市", "柳州市", "桂林市"],
  云南省: ["昆明市", "曲靖市", "大理白族自治州"],
  贵州省: ["贵阳市", "遵义市"],
  内蒙古自治区: ["呼和浩特市", "包头市", "鄂尔多斯市"],
  新疆维吾尔自治区: ["乌鲁木齐市", "喀什地区"],
  甘肃省: ["兰州市", "天水市"],
  海南省: ["海口市", "三亚市"],
  宁夏回族自治区: ["银川市"],
  青海省: ["西宁市"],
  西藏自治区: ["拉萨市"],
};

export interface ParsedAddress {
  name?: string;
  phone?: string;
  region?: string;
  detail?: string;
}

/**
 * 轻量地址智能粘贴解析：
 * 支持类似 "演示客户 10000002222 浙江省杭州市演示区演示路12号" 或带逗号/换行的文本。
 */
export function parseSmartAddress(raw: string): ParsedAddress {
  const text = raw
    .replace(/(收货人|姓名|联系人|电话|手机|地址|收件地址)[：:]/g, " ")
    .replace(/[,，;；\n\r\t]+/g, " ")
    .replace(/\s+/g, " ")
    .trim();
  if (!text) return {};

  const result: ParsedAddress = {};

  // 1. 提取 11 位手机号
  const phoneMatch = text.match(/(?:1[3-9]\d{9}|1000000\d{4})/);
  let rest = text;
  if (phoneMatch) {
    result.phone = phoneMatch[0];
    rest = rest.replace(phoneMatch[0], " ").replace(/\s+/g, " ").trim();
  }

  // 2. 匹配省份与城市
  let matchedProv = "";
  let matchedCity = "";
  for (const prov of Object.keys(PROVINCES)) {
    const shortProv = prov.replace(/(省|市|壮族自治区|维吾尔自治区|回族自治区|自治区)$/, "");
    if (rest.includes(prov)) {
      matchedProv = prov;
      break;
    }
    if (shortProv.length >= 2 && rest.includes(shortProv)) {
      matchedProv = prov;
      break;
    }
  }

  if (matchedProv) {
    for (const city of PROVINCES[matchedProv]) {
      const shortCity = city.replace(/(市|区)$/, "");
      if (rest.includes(city) || (shortCity.length >= 2 && rest.includes(shortCity))) {
        matchedCity = city;
        break;
      }
    }
  }

  // 3. 拆分姓名与地址
  const tokens = rest.split(" ").filter(Boolean);
  if (tokens.length >= 2) {
    // 较短且不含省市/路/号字样的词优先识别为姓名
    const nameIdx = tokens.findIndex(
      (t) => t.length >= 2 && t.length <= 5 && !/[省市区县路街道号楼室村镇]/.test(t)
    );
    if (nameIdx !== -1) {
      result.name = tokens[nameIdx];
      tokens.splice(nameIdx, 1);
    }
  }

  const addrText = tokens.join(" ").trim();
  // 提取区县
  const districtMatch = addrText.match(/([^\s省市]{2,5}(?:区|县|旗))/);
  const district = districtMatch ? districtMatch[1] : "";

  const regionParts = [matchedProv, matchedCity, district].filter(Boolean);
  if (regionParts.length > 0) {
    result.region = Array.from(new Set(regionParts)).join(" ");
  }

  // 尽量剥离省市区前缀得到详细地址
  let detail = addrText;
  if (matchedProv) {
    const shortProv = matchedProv.replace(/(省|市|壮族自治区|维吾尔自治区|回族自治区|自治区)$/, "");
    detail = detail.replace(matchedProv, "").replace(shortProv, "");
  }
  if (matchedCity) {
    const shortCity = matchedCity.replace(/(市|区)$/, "");
    detail = detail.replace(matchedCity, "").replace(shortCity, "");
  }
  if (district) {
    detail = detail.replace(district, "");
  }
  detail = detail.replace(/^[\s,，-]+/, "").trim();
  if (detail) {
    result.detail = detail;
  }

  return result;
}
