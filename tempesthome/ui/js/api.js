// Calls into Python. The address of the page contains the key the local server asks for.

export async function call(name, values = {}) {
  let reply;
  try {
    reply = await (await fetch(`api/${name}`, { method: 'POST', body: JSON.stringify(values) })).json();
  } catch {
    throw new Error('TempestHome does not answer. Please start it again.');
  }
  if (!reply.ok) throw new Error(reply.error);
  return reply.data;
}
