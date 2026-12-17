# GLORY Bot — OB56 FINAL REPORT (আলামিন)

## ✅ SOLVED: OB56 AES KEY + IV

```
KEY = 4>!?DMF*4U+:T$.4
IV  = tru1*eN!tIC.b}j~
```

### কীভাবে বের হলো (কোনো Frida ছাড়া, সম্পূর্ণ static)
1. `libil2cpp.so` (185MB) স্ক্যান করে দেখা গেল অর্ধেক `.text` **XOR 0xE8** দিয়ে encrypt করা (libthor_utils-এর মতোই)।
2. এনক্রিপ্টেড জোনগুলো decrypt করে `libil2cpp_dec.so` বানানো হলো।
3. `dump.cs`-এর RVA এই build-এর সাথে মেলে না — তাই `global-metadata-dec.dat` থেকে
   `GCommon.HttpManager` টাইপ → method tokens (Init rid 289389, Encrypt rid 289406) বের করে
   libil2cpp-এর `.rela.dyn` relocation + Assembly-CSharp codeGenModule methodPointers array
   (vaddr 0xa7fe198) দিয়ে আসল address মেলানো হলো: **Init=0x8810d30, Encrypt=0x88141c8**.
4. `HttpManager::Init`-এর disassembly-তে key/IV দুটি 16-byte char array হিসেবে
   হরেক-হরেক byte করে inline বানানো — সেখান থেকে সরাসরি পড়া গেল।
5. HAR oracle-এ verify: ৩টা OB56 ciphertext নিখুঁত plaintext protobuf-এ decrypt হয়েছে।

## ✅ LIVE TEST (সব ২০০/কাজ করে)
| ধাপ | ফলাফল |
|---|---|
| guest create → grant → MajorRegister → MajorLogin (OB56+new key) | ✅ JWT, ACTIVE (uid 8581275388) |
| GetClanMainPageInfo (clan 3107889599) | ✅ "SYLHET!!TOP1" 35/35, level 4, BD |
| RequestJoinClan | ✅ protocol gate পাস — আর `BR_PROTOCOL_NOT_AVAILABLE` নেই |

## ⚠️ শুধু অবশিষ্ট (কোডের সমস্যা না)
- Guild **SYLHET!!TOP1 full (35/35)** + fresh account level কম (`BR_CLAN_ACCOUNT_LEVEL_NOT_ENOUGH`)।
  লেভেল হলে বা জায়গা হলে join হবে — সার্ভার পাথ পুরো খোলা।

## বট কোড আপডেট
- `guest_generator.py`: Config.AES_KEY/AES_IV (নতুন), RELEASE_VER="OB56"
- `app.py`: AES_KEY/AES_IV globals, সব ReleaseVersion "OB56", version fallback OB56/2.132.5
