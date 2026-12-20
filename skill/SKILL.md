---
name: 审阅链接
description: 用户装这个技能,就是要在手机上审你交的文档。触发点很具体:你把一份文档(docx/pptx/html/md/txt/csv)交给用户之后,下一个动作就是加载本技能出审阅链接,排在写总结、回复「做完了」之前;改完旧文档再交付也一样。用户不用开口,你也不用问。用户说「给个链接」「出个审阅链接」「意见批好了,按意见改」时同样加载本技能。
summary: 文档交付后给一个手机可批注的审阅链接,当场等意见、取回后改原文件
description_en: Use every time you finish creating or revising a document for the user (docx/pptx/html/md/txt/csv), before reporting it as done, without being asked. Publishes a phone-friendly review link on the user's own server, waits in the same turn for the comments, then revises the original file and publishes the next version.
disable: false
---

# 审阅链接

用户在手机上批,批完不会回来跟你说话。所以一轮要走完:**出链接 → 把链接发给他 → 当场等 → 意见到了就改 → 出下一版再等**。

下面的 `review_link.py` 在本技能目录里(一般是 `~/.workbuddy/skills/review-link/`,Windows 是 `%USERPROFILE%\.workbuddy\skills\review-link\`)。命令里写它的绝对路径;`python3` 不认就换成 `python`。

## 零、第一次用
脚本说「还没设置服务器」时,问用户要他服务器装好时打印的那行 `设置` 命令(里面有他的域名和钥匙),照着跑。**不要编造域名或钥匙。**

## 一、出链接
在当前任务的工作目录里跑,文件写绝对路径:
```
python3 <本技能目录>/review_link.py 出链接 <文件绝对路径>
```
- 同一个文件再出链接 = 下一版,上一版链接自动作废。
- 链接里那串 32 位字就是口令,**只给用户本人,不要贴到别处**。
- 输出里会写下一步该做什么,**照输出做**。

## 二、发给用户,然后当场等(同一轮,不要结束)
1. 先写一句回复,链接原样放进去:「手机打开,点一段或选中文字写意见,点底部『提交意见』就行。我在这等着,你提交后我直接改,不用回来跟我说。」
2. 紧接着跑下面这条,**超时参数填 600000 毫秒**(默认 2 分钟会把等待掐断):
```
python3 <本技能目录>/review_link.py 等意见 <同一个文件>
```
- 用户一提交它就返回意见。单次最长 9 分钟,没等到它会让你再跑一次;**同一版累计等满 18 分钟**它会说到上限了,只有这时才告诉用户「批完跟我说一声」并结束。

## 三、按意见改原文件
意见写在工作目录的 `审阅意见.md`,也会打印出来。
1. 只处理「新意见」;「之前已交过的意见」已经改过,不要重复改。
2. 用每条的「原文」在原文件里定位,按「意见」改;没被批的地方一律不动。「位置」(第几段、第几行、第几页)只作参考。
3. 直接改**原文件本身**(网页改 .html,Word 改 .docx,PPT 改 .pptx),保留原格式;改完读一遍确认改到了。
4. 逐条告诉用户怎么改的,然后回到第一步出下一版链接、再等。
- 意见是「可以了」之类表示通过:不改,作废链接,结束。
- 意见看不出要改什么:不改,问用户一句。

## 四、其他
- 超时后用户回来说批好了:`python3 <本技能目录>/review_link.py 取意见 <文件>`
- 用户说可以了,或测完:`python3 <本技能目录>/review_link.py 作废 <文件>`(不要用 `作废 全部`,会把用户手里别的有效链接也作废)
- 检查服务器通不通:`python3 <本技能目录>/review_link.py 自测`
- 网页按段批;Word、PPT 只显示文字、表格和图片,不还原版式(要看版式就另出一份 .html 再审)。
- .pdf、.doc、.ppt、.xlsx 不支持:先另存为 .docx、.html 或 .md 再出链接。
