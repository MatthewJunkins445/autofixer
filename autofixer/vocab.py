"""Words the base dictionary is missing: chat slang and tech terms.

They're treated as known (never corrected). They're added with a low count so
they rarely win as a correction for something else.
"""

EXTRA_COUNT = 1000

SLANG = """
lol lols lmao lmfao rofl btw idk idc tbh imo imho omg omw ngl smh fyi afaik iirc brb gtg
ttyl irl ikr nvm pls plz thx ty np yw wyd hbu gg wp ez fr rn lowkey highkey gonna wanna
gotta kinda sorta dunno yeah yea nah nope yep yup ok okay kk hmm hmmm ugh meh lmk asap
tho cuz bc ya bro sis fam vibe vibes sus noob noobs emoji emojis meme memes selfie selfies
haha hahaha hehe xd ofc ily wtf wth jk tldr og ew bae idek istg wya iykyk ong
"""

TECH = """
app apps alt ctrl esc fn pc pcs laptop
json yaml yml toml xml html css js ts jsx tsx csv sql nosql api apis sdk sdks cli gui ui ux
url urls uri http https ssh ssl tls tcp udp dns ipv4 ipv6 vpn wifi lan wan cpu gpu ram
ssd hdd usb hdmi ios macos linux ubuntu debian fedora wsl github gitlab bitbucket git npm
npx pnpm pip pipx conda venv pytest numpy pandas scipy matplotlib django flask fastapi react
vue svelte nextjs nodejs deno webpack vite eslint prettier typescript javascript golang
kotlin csharp dotnet powershell bash zsh sudo grep sed awk vim neovim emacs vscode intellij
docker dockerfile kubernetes kubectl helm terraform ansible nginx redis postgres postgresql
mysql sqlite mongodb kafka rabbitmq aws azure gcp serverless oauth jwt saml sso mfa totp
regex regexp async stdin stdout stderr localhost repo repos config configs env dotenv init
auth devops prod staging backend frontend fullstack webhook webhooks endpoint endpoints
middleware runtime namespace namespaces boolean enum enums struct structs tuple tuples dict
dicts int str bool args kwargs param params llm llms ollama openai anthropic claude chatgpt
gpt gemini copilot huggingface pytorch tensorflow figma notion slack discord reddit twitch
tiktok youtube instagram whatsapp spotify netflix iphone ipad android airpods bluetooth
splunk sysmon wazuh semgrep mitre siem soc edr xdr cve cves malware phishing ransomware
ddos pentest pentesting infosec appsec devsecops yara suricata zeek kibana grafana prometheus
datadog
"""

EXTRA_WORDS = frozenset((SLANG + TECH).split())
