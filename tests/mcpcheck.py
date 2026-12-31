import os,sys,tempfile,asyncio
from pathlib import Path
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client
base=Path(__file__).resolve().parents[1]/"app"
async def test(a):
 with tempfile.TemporaryDirectory() as tmp:
  params=StdioServerParameters(command=sys.executable,args=['-B',str(base/'relay_mcp.py'),a],env={'HOME':tmp,'USERPROFILE':tmp})
  async with stdio_client(params) as (r,w):
   async with ClientSession(r,w) as s:
    await s.initialize()
    assert {t.name for t in (await s.list_tools()).tools}=={'relay_status','relay_read','relay_reply'}
    result=await s.call_tool('relay_status',{})
    assert not result.isError and a in result.content[0].text
    print(a,'MCP OK')
async def main():await asyncio.gather(*(test(a) for a in ['GPT','Gemini','Claude']))
asyncio.run(main())
