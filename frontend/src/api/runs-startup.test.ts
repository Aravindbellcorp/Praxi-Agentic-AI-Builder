import { afterEach, expect, it, vi } from 'vitest';
import { api } from './client';
import { useBackend } from './state';

afterEach(() => { vi.restoreAllMocks(); vi.useRealTimers(); window.history.replaceState({}, '', '/app'); });

async function boot(workspace: string, path: string) {
  window.history.replaceState({}, '', path);
  useBackend.setState({status:'loading',session:null});
  vi.spyOn(api,'session').mockResolvedValue({auth:{subject:{workspace_id:workspace,subject_id:'client'}},mode:'development'} as never);
  const catalog=vi.spyOn(api,'request').mockResolvedValue({items:[]} as never);
  vi.spyOn(api,'overview').mockResolvedValue({items:[],next_sequence:0} as never);
  const ready=useBackend.getState().initialize();
  await Promise.resolve();await Promise.resolve();
  return {ready,catalog};
}

it('makes the Subway Runs session ready before starting unrelated catalog requests',async()=>{
  vi.useFakeTimers();const {ready,catalog}=await boot('client-subway','/app/runs');
  expect(useBackend.getState().status).toBe('connected');
  expect(catalog).not.toHaveBeenCalled();
  await vi.advanceTimersByTimeAsync(1999);expect(catalog).not.toHaveBeenCalled();
  await vi.advanceTimersByTimeAsync(1);await ready;
  expect(catalog).toHaveBeenCalledTimes(2);expect(api.overview).toHaveBeenCalledOnce();
});

it.each([['client-simpsons','/app/runs'],['client-subway','/app/workflows']])('preserves startup for %s on %s',async(workspace,path)=>{
  const {ready,catalog}=await boot(workspace,path);await ready;
  expect(catalog).toHaveBeenCalledTimes(2);expect(api.overview).toHaveBeenCalledOnce();
});
