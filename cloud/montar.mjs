// Junta gateway e portal de consentimento em um unico Worker, pronto para a conta do operador.
// Uso: node cloud/montar.mjs <pasta-de-saida> <nome-do-worker>
// Le cloud/consent/config.local.json (somente dados publicos) depois de "npm install" em cloud/consent.
import {execFileSync} from "node:child_process";
import {cp,copyFile,mkdir,readFile,rename,rm,writeFile} from "node:fs/promises";
import {resolve,join,dirname} from "node:path";
import {fileURLToPath} from "node:url";
import {validateConfig} from "./consent/security.mjs";
const here=dirname(fileURLToPath(import.meta.url));
const [target,name]=process.argv.slice(2);
if(!target||!/^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(name||""))throw new Error("Uso: node cloud/montar.mjs <pasta-de-saida> <nome-do-worker>");
const consent=join(here,"consent"),out=resolve(target),page=join(out,"public","oauth","consent");
const config=validateConfig(JSON.parse(await readFile(join(consent,"config.local.json"),"utf8")));
if(!new URL(config.gatewayOrigin).hostname.startsWith(name+"."))throw new Error("gatewayOrigin nao corresponde ao nome do Worker.");
await rm(join(consent,"dist"),{recursive:true,force:true});
execFileSync(process.execPath,[join(consent,"build.mjs")],{stdio:"inherit"});
await rm(join(out,"public"),{recursive:true,force:true});
await mkdir(page,{recursive:true});
await cp(join(consent,"dist"),page,{recursive:true});
await rename(join(page,"_headers"),join(out,"public","_headers"));
for(const f of ["gateway.mjs","tool-schema.mjs"])await copyFile(join(here,"worker",f),join(out,f));
const clients=Object.fromEntries(config.clients.map(c=>[c.id,c.provider]));
const q=JSON.stringify; // Strings JSON simples tambem sao strings TOML basicas validas.
await writeFile(join(out,"wrangler.toml"),`name = ${q(name)}
main = "gateway.mjs"
compatibility_date = "2026-12-01"
workers_dev = true
preview_urls = false

[observability]
enabled = false

[assets]
directory = "./public"

# Somente valores publicos. MC_GATEWAY_KEY fica nos segredos do Worker, nunca aqui.
[vars]
PUBLIC_ORIGIN = ${q(config.gatewayOrigin)}
SUPABASE_URL = ${q(config.supabaseUrl)}
SUPABASE_PUBLISHABLE_KEY = ${q(config.publishableKey)}
CONSENT_ORIGIN = ${q(config.gatewayOrigin)}
MCP_ORIGINS = "[]"
OAUTH_CLIENTS = ${q(JSON.stringify(clients))}

[[ratelimits]]
name = "IP_LIMIT"
namespace_id = "21001"
simple = { limit = 120, period = 60 }

[[ratelimits]]
name = "CREDENTIAL_LIMIT"
namespace_id = "21002"
simple = { limit = 60, period = 60 }
`);
await writeFile(join(out,".gitignore"),"node_modules/\n.wrangler/\n.dev.vars*\n.env*\n");
console.log("Pacote pronto em "+out);
