<ol aria-busy="true" aria-label="Chargement des sujets">
	{#each { length: 7 }, i (i)}
		<li class="squelette" aria-hidden="true">
			<span class="sq" style="width:34%"></span>
			<span class="sq l" style="width:88%"></span>
			<span class="sq" style="width:96%"></span>
			<span class="sq" style="width:62%"></span>
		</li>
	{/each}
</ol>
